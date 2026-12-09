#!/usr/bin/env bash
# Compiles ArgFuscator's TypeScript into a single ES5 global-scope bundle that the
# headless harness (run_harness.js) loads inside a Node `vm` sandbox.
#
# Usage: build_bundle.sh <path-to-argfuscator/src> <output-bundle.js>
# Requires a local TypeScript (no npm install):
#   NODE=/opt/node22/bin/node  TSC=/opt/node22/lib/node_modules/typescript/bin/tsc
set -euo pipefail
SRC="${1:?argfuscator src dir}"
OUT="${2:?output bundle path}"
NODE="${NODE:-/opt/node22/bin/node}"
TSC="${TSC:-/opt/node22/lib/node_modules/typescript/bin/tsc}"
cd "$SRC"
# Order matters: Types (incl. class Modifier) must precede the Modifier subclasses
# so the @Modifier.Register / @Modifier.AddArgument decorators resolve at load time.
"$NODE" "$TSC" --ignoreConfig --ignoreDeprecations 6.0 \
  --outFile "$OUT" \
  --target ES5 --experimentalDecorators --lib dom,es2019 \
  --removeComments --noEmitOnError false --skipLibCheck \
  Types/Argument.ts Types/Sed.ts Types/Token.ts Types/Helper.ts Types/Json.ts Types/Modifier.ts \
  Modifiers/CharacterInsertion.ts Modifiers/FilePathTransformer.ts Modifiers/OptionCharSubstitution.ts \
  Modifiers/QuoteInsertion.ts Modifiers/RandomCase.ts Modifiers/Regex.ts Modifiers/ReorderArgs.ts \
  Modifiers/Sed.ts Modifiers/Shorthands.ts Modifiers/UrlTransformer.ts \
  code.ts || true   # tsc exits non-zero on DOM type errors but still emits the bundle
test -s "$OUT" && echo "bundle: $OUT ($(wc -c < "$OUT") bytes)"
