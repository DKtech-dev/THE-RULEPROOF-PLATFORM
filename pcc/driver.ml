(* pcc-check: reads a RuleProof proof-carrying certificate and checks its claim with the
   checkers extracted from formal/theories/Pcc.v.

   Trusted here (see docs/infinity/FORMAL_CONTRACT.md, "trusted computing base"): this parser,
   which builds the Coq data the extracted checker receives, and the class-table validation
   below. The checkers themselves are extracted from machine-checked definitions.

   Format: line-oriented, '#' starts a comment. Blocks:
     classes N / class K LO HI     class table (character intervals of each class)
     nfa NAME ... end              i q.. / f q.. / e Q LABEL Q'   (LABEL: '-' or lo-hi,lo-hi)
     sft NAME ... end              i q.. / f q.. / t Q GUARD OUT Q'  (OUT: N | C | S:lo-hi,..)
     stage NAME T B ... end        m A T R (functional bisimulation) / d A T (dead configuration)
     inv NAME ... end              Q S1 S2 ...   (one inclusion-invariant entry per line)
     word NAME x1 x2 ...
     rej NAME ... end              one state set per line ('-' for the empty set)
     wstage NAME T OUTWORD T0 ... end   IDX K E  ('-' for none)
     claim robust A STAGES INV
     claim repair A H STAGES INV1 INV3
     claim least A H STAGES INV1 INV3 INV5
     claim evadable A WORD_C WORD_X WSTAGES REJ
   STAGES / WSTAGES: comma-separated names, '-' for none.

   Character-level stages (header 'PCC 2'; formal/theories/CharStage.v). The checker computes
   each class transducer as alpha of the character transducer and decides the conditions of
   Proposition A itself:
     flip CP CP'                   one-character case-flip table entry
     guard IDX CHARIVS CLASSIVS    guard table (IDX = 0, 1, ... in order)
     out IDX N | C | S:CHARIVS:CLASSIVS | F:CLASSIVS | FC
                                   output table: none, copy, set, flip into a class set,
                                   flip with a class copy
     kind IDX GIDX|- OIDX          kinds (guard index or '-' for epsilon, output index)
     csft NAME ... end             i q.. / f q.. / t Q KIND Q'
     cstage NAME CSFT B ... end    as stage
     claim robust_c A CSTAGES INV
     claim repair_c A H CSTAGES INV1 INV3
     claim least_c A H CSTAGES INV1 INV3 INV5
   The class function given to the checker is the class table, with its intervals split at
   every flip key and value (and their successors), plus one extra class for the code points
   above 0x10FFFF.
   Exit status: 0 verified, 1 rejected, 2 malformed, 3 resource error (no verdict). *)

open Pcc_checker

exception Malformed of string

let fail fmt = Printf.ksprintf (fun s -> raise (Malformed s)) fmt

let nat s =
  match int_of_string_opt s with
  | Some n when n >= 0 && n < 1 lsl 40 -> n
  | _ -> fail "not a natural number: %S" s

let ivs s : iv =
  if s = "" then fail "empty interval list" else
  List.map (fun p ->
      match String.split_on_char '-' p with
      | [a; b] -> let lo = nat a and hi = nat b in
        if lo > hi then fail "empty interval %s" p else (lo, hi)
      | _ -> fail "bad interval %S" p) (String.split_on_char ',' s)

let words line =
  List.filter (fun w -> w <> "") (String.split_on_char ' ' (String.trim line))

let nfas = Hashtbl.create 16
let sfts = Hashtbl.create 16
let stages = Hashtbl.create 16
let invs = Hashtbl.create 16
let wordsT = Hashtbl.create 16
let rejs = Hashtbl.create 16
let wstages = Hashtbl.create 16
let classes = ref (-1)
let class_iv : (int * int * int) list ref = ref []
let claim = ref None
let version = ref 1
let flips : (int * int) list ref = ref []
let guards : (int * (iv * iv)) list ref = ref []
let outs : (int * odat) list ref = ref []
let kinds : (int * (int option * int)) list ref = ref []
let csfts = Hashtbl.create 16
let cstages = Hashtbl.create 16
let max_class = ref (-1)

let note_iv (i : iv) = List.iter (fun (_, hi) -> if hi > !max_class then max_class := hi) i

let fresh tbl kind name =
  if Hashtbl.mem tbl name then fail "%s %s defined twice" kind name

let find tbl kind name =
  match Hashtbl.find_opt tbl name with Some v -> v | None -> fail "unknown %s %s" kind name

let names s = if s = "-" then [] else String.split_on_char ',' s

let parse ic =
  let lineno = ref 0 in
  let next () =
    let rec go () =
      incr lineno;
      let l = input_line ic in
      let l = match String.index_opt l '#' with Some i -> String.sub l 0 i | None -> l in
      if String.trim l = "" then go () else words l
    in go ()
  in
  (match (try next () with End_of_file -> fail "empty file") with
   | ["PCC"; "1"] -> ()
   | ["PCC"; "2"] -> version := 2
   | _ -> fail "missing header 'PCC 1' or 'PCC 2'");
  let block f =
    let rec go acc = match next () with ["end"] -> List.rev acc | ws -> go (f ws :: acc) in
    go []
  in
  (try
     while true do
       match next () with
       | ["meta"] | "meta" :: _ -> ()
       | ["classes"; n] -> classes := nat n
       | ["class"; k; lo; hi] -> class_iv := (nat k, nat lo, nat hi) :: !class_iv
       | ["nfa"; name] ->
         fresh nfas "nfa" name;
         let ini = ref [] and fin = ref [] in
         let es = List.concat (block (function
             | "i" :: qs -> ini := !ini @ List.map nat qs; []
             | "f" :: qs -> fin := !fin @ List.map nat qs; []
             | ["e"; q; "-"; q'] -> [(nat q, (None, nat q'))]
             | ["e"; q; l; q'] -> let l = ivs l in note_iv l; [(nat q, (Some l, nat q'))]
             | ws -> fail "bad nfa line: %s" (String.concat " " ws))) in
         Hashtbl.add nfas name { ninit = !ini; nfin = !fin; nes = es }
       | ["sft"; name] ->
         fresh sfts "sft" name;
         let ini = ref [] and fin = ref [] in
         let out s = match s with
           | "N" -> ONone | "C" -> OCopy
           | _ when String.length s > 2 && String.sub s 0 2 = "S:" ->
             let l = ivs (String.sub s 2 (String.length s - 2)) in note_iv l; OSet l
           | _ -> fail "bad output %S" s in
         let es = List.concat (block (function
             | "i" :: qs -> ini := !ini @ List.map nat qs; []
             | "f" :: qs -> fin := !fin @ List.map nat qs; []
             | ["t"; q; g; o; q'] ->
               let g = if g = "-" then None else (let l = ivs g in note_iv l; Some l) in
               [(nat q, ((g, out o), nat q'))]
             | ws -> fail "bad sft line: %s" (String.concat " " ws))) in
         Hashtbl.add sfts name { tinit = !ini; tfin = !fin; tes = es }
       | ["stage"; name; t; b] ->
         fresh stages "stage" name;
         let t = find sfts "sft" t and b = find nfas "nfa" b in
         let mu = ref [] and dead = ref [] in
         ignore (block (function
             | ["m"; a; t; r] -> mu := (nat a, (nat t, nat r)) :: !mu
             | ["d"; a; t] -> dead := (nat a, nat t) :: !dead
             | ws -> fail "bad stage line: %s" (String.concat " " ws)));
         Hashtbl.add stages name { st_t = t; st_b = b; st_mu = List.rev !mu; st_dead = List.rev !dead }
       | ["inv"; name] ->
         fresh invs "inv" name;
         let es = block (function
             | q :: ss -> (nat q, List.map nat ss)
             | [] -> fail "empty inv line") in
         Hashtbl.add invs name es
       | "word" :: name :: xs -> fresh wordsT "word" name; Hashtbl.add wordsT name (List.map nat xs)
       | ["rej"; name] ->
         fresh rejs "rej" name;
         Hashtbl.add rejs name (block (function ["-"] -> [] | ss -> List.map nat ss))
       | ["wstage"; name; t; u; t0] ->
         fresh wstages "wstage" name;
         let t = find sfts "sft" t and u = find wordsT "word" u in
         let opt s = if s = "-" then None else Some (nat s) in
         let steps = block (function
             | [i; k; e] -> ((nat i, opt k), opt e)
             | ws -> fail "bad wstage line: %s" (String.concat " " ws)) in
         Hashtbl.add wstages name (((t, u), nat t0), steps)
       | ["flip"; k; v] when !version = 2 ->
        if List.mem_assoc (nat k) !flips then fail "flip %s: repeated key" k;
        flips := (nat k, nat v) :: !flips
       | ["guard"; i; c; k] when !version = 2 ->
         if nat i <> List.length !guards then fail "guard %s out of order" i;
         let kl = ivs k in note_iv kl; guards := (nat i, (ivs c, kl)) :: !guards
       | ["out"; i; o] when !version = 2 ->
         if nat i <> List.length !outs then fail "out %s out of order" i;
         let d = match String.split_on_char ':' o with
           | ["N"] -> DNone | ["C"] -> DCopy | ["FC"] -> DFlipCopy
           | ["S"; c; k] -> let kl = ivs k in note_iv kl; DSet (ivs c, kl)
           | ["F"; k] -> let kl = ivs k in note_iv kl; DFlipSet kl
           | _ -> fail "bad out %S" o in
         outs := (nat i, d) :: !outs
       | ["kind"; i; g; o] when !version = 2 ->
         if nat i <> List.length !kinds then fail "kind %s out of order" i;
         kinds := (nat i, ((if g = "-" then None else Some (nat g)), nat o)) :: !kinds
       | ["csft"; name] when !version = 2 ->
         fresh csfts "csft" name;
         let ini = ref [] and fin = ref [] in
         let es = List.concat (block (function
             | "i" :: qs -> ini := !ini @ List.map nat qs; []
             | "f" :: qs -> fin := !fin @ List.map nat qs; []
             | ["t"; q; k; q'] -> [(nat q, (nat k, nat q'))]
             | ws -> fail "bad csft line: %s" (String.concat " " ws))) in
         Hashtbl.add csfts name (!ini, !fin, es)
       | ["cstage"; name; t; b] when !version = 2 ->
         fresh cstages "cstage" name;
         let (ini, fin, es) = find csfts "csft" t and b = find nfas "nfa" b in
         let mu = ref [] and dead = ref [] in
         ignore (block (function
             | ["m"; a; t; r] -> mu := (nat a, (nat t, nat r)) :: !mu
             | ["d"; a; t] -> dead := (nat a, nat t) :: !dead
             | ws -> fail "bad cstage line: %s" (String.concat " " ws)));
         Hashtbl.add cstages name { cs_init = ini; cs_fin = fin; cs_tes = es; cs_b = b;
                                    cs_mu = List.rev !mu; cs_dead = List.rev !dead }
       | "claim" :: rest ->
         if !claim <> None then fail "more than one claim";
         claim := Some rest
       | ws -> fail "line %d: unknown directive: %s" !lineno (String.concat " " ws)
     done
   with End_of_file -> ())

(* the class table must partition [0, 0x10FFFF], and every class used must exist *)
let validate_classes () =
  if !classes < 0 then fail "no class table";
  let ivs = List.sort compare (List.map (fun (k, lo, hi) -> (lo, hi, k)) !class_iv) in
  let next = List.fold_left (fun expect (lo, hi, k) ->
      if lo <> expect then fail "class table: gap or overlap at %d" lo;
      if hi < lo then fail "class table: empty interval";
      if k >= !classes then fail "class table: class %d out of range" k;
      hi + 1) 0 ivs in
  if next <> 0x110000 then fail "class table does not cover all code points";
  let seen = Array.make !classes false in
  List.iter (fun (_, _, k) -> seen.(k) <- true) ivs;
  Array.iteri (fun k b -> if not b then fail "class %d has no characters" k) seen;
  if !max_class >= !classes then fail "a label uses class %d >= %d" !max_class !classes

(* PCC 2 tables: every index names an existing entry, and output 0 is N (the checker also
   checks the default kind (None, 0), and an index past the end would silently take a default) *)
let validate_tables () =
  let ng = List.length !guards and no = List.length !outs and nk = List.length !kinds in
  (match List.assoc_opt 0 !outs with
   | Some DNone | None -> ()
   | Some _ -> fail "out 0 must be N");
  List.iter (fun (i, (g, o)) ->
      (match g with Some g when g >= ng -> fail "kind %d: no guard %d" i g | _ -> ());
      if o >= no then fail "kind %d: no out %d" i o) !kinds;
  Hashtbl.iter (fun name (_, _, es) ->
      List.iter (fun (_, (k, _)) -> if k >= nk then fail "csft %s: no kind %d" name k) es) csfts

(* the class function for CharStage: class-table intervals split at the flip points, plus a
   class of its own for the code points above 0x10FFFF *)
let char_ctx () =
  validate_tables ();
  let pts = Hashtbl.create 4096 in
  List.iter (fun (k, v) -> List.iter (fun x -> if x <= 0x110000 then Hashtbl.replace pts x ())
                [k; k + 1; v; v + 1]) !flips;
  let ivs = List.sort compare (List.map (fun (k, lo, hi) -> (lo, hi, k)) !class_iv) in
  let segs = List.concat_map (fun (lo, hi, k) ->
      let cuts = Hashtbl.fold (fun x () acc -> if x > lo && x <= hi then x :: acc else acc) pts [] in
      List.map (fun s -> (s, k)) (lo :: List.sort compare cuts)) ivs in
  let segs = segs @ [(0x110000, !classes)] in
  let arr l = List.map snd (List.sort compare l) in
  (segs, !classes + 1, List.rev !flips, arr !guards, arr !outs, arr !kinds)

let run () =
  let ic = if Array.length Sys.argv > 1 then open_in Sys.argv.(1) else stdin in
  parse ic;
  validate_classes ();
  let st s = List.map (find stages "stage") (names s) in
  let nfa = find nfas "nfa" and inv = find invs "inv" in
  let cst s = List.map (find cstages "cstage") (names s) in
  match !claim with
  | Some ["robust"; a; s; i] -> "robust", check_robust (nfa a) (st s) (inv i)
  | Some ["repair"; a; h; s; i1; i3] -> "repair", check_repair (nfa a) (nfa h) (st s) (inv i1) (inv i3)
  | Some ["least"; a; h; s; i1; i3; i5] ->
    "least", check_least (nfa a) (nfa h) (st s) (inv i1) (inv i3) (inv i5)
  | Some ["evadable"; a; c; x; w; r] ->
    let ws = List.map (find wstages "wstage") (names w) in
    "evadable", check_evadable (nfa a) (find wordsT "word" c) (find wordsT "word" x) ws (find rejs "rej" r)
  | Some ("robust_c" :: _) when !version <> 2 -> fail "claim robust_c needs PCC 2"
  | Some ["robust_c"; a; s; i] ->
    let (sg, n, tb, g, o, k) = char_ctx () in
    "robust_c", check_robust_c sg n tb g o k (nfa a) (cst s) (inv i)
  | Some ("repair_c" :: _) when !version <> 2 -> fail "claim repair_c needs PCC 2"
  | Some ["repair_c"; a; h; s; i1; i3] ->
    let (sg, n, tb, g, o, k) = char_ctx () in
    "repair_c", check_repair_c sg n tb g o k (nfa a) (nfa h) (cst s) (inv i1) (inv i3)
  | Some ("least_c" :: _) when !version <> 2 -> fail "claim least_c needs PCC 2"
  | Some ["least_c"; a; h; s; i1; i3; i5] ->
    let (sg, n, tb, g, o, k) = char_ctx () in
    "least_c", check_least_c sg n tb g o k (nfa a) (nfa h) (cst s) (inv i1) (inv i3) (inv i5)
  | Some ws -> fail "bad claim: %s" (String.concat " " ws)
  | None -> fail "no claim"

let () =
  (* R36: the overflow argument for extracted nat-as-int assumes 63-bit OCaml ints. *)
  if Sys.int_size < 63 then begin
    Printf.printf "ERROR pcc-check needs 63-bit OCaml ints (Sys.int_size = %d; no verdict)\n" Sys.int_size;
    exit 3
  end;
  match run () with
  | (kind, true) -> Printf.printf "VERIFIED %s\n" kind; exit 0
  | (kind, false) -> Printf.printf "REJECTED %s\n" kind; exit 1
  | exception Malformed m -> Printf.printf "MALFORMED %s\n" m; exit 2
  | exception Sys_error m -> Printf.printf "MALFORMED %s\n" m; exit 2
  | exception Stack_overflow -> Printf.printf "ERROR stack overflow (no verdict)\n"; exit 3
  | exception Out_of_memory -> Printf.printf "ERROR out of memory (no verdict)\n"; exit 3
