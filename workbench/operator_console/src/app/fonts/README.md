# The font of the Aroh look in the operator console

`Geist-Variable.woff2` is Geist Sans, the variable file of version 1.7.2 of the
`geist` package. Its licence is the SIL Open Font License 1.1 (`OFL.txt`).
Geist declares no Reserved Font Name. The file has no change.

Only the brand layer of `../globals.css` reads it, in one `@font-face` rule
with the family name `Aroh Geist`. A build without `BRAND=aroh` has no rule
that names that family, so a browser never gets the file there.

`workbench/control_plane/src/lib/brandLayer.test.ts` holds this: the console
layout loads no font, and only a rule that names the brand uses the family.
