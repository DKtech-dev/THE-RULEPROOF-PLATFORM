# pcc-check: the certificate checker. The checking functions are extracted from
# formal/theories/Pcc.v (make -C ../formal theories/PccExtract.vo regenerates extracted/).
OCAMLOPT ?= ocamlopt
pcc-check: extracted/pcc_checker.mli extracted/pcc_checker.ml driver.ml
	cp extracted/pcc_checker.mli extracted/pcc_checker.ml .
	$(OCAMLOPT) -O3 -o $@ pcc_checker.mli pcc_checker.ml driver.ml 2>/dev/null || \
	$(OCAMLOPT) -o $@ pcc_checker.mli pcc_checker.ml driver.ml
	rm -f pcc_checker.ml pcc_checker.mli *.cm* *.o
clean:
	rm -f pcc-check *.cm* *.o
