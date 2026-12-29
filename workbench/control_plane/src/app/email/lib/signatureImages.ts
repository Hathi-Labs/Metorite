// The two picture warnings of a signature (WS-17 SG-3c,
// `email_app_master_plan.md` §23.3.2 and §23.3.10). An old signature can hold a
// picture inside its text, and Gmail does not show that. A dark logo on a clear
// background disappears when a mail app turns dark. Pure functions, except
// `onWhite`, which takes its canvas as an argument for the test.
import type { SignatureImage } from "./api";

/** One `src` of an `<img>`, in each form of a quote. A quoted value before it
 *  may hold a `>`. */
const IMG_SRC = /<img\b(?:[^>"']|"[^"]*"|'[^']*')*?\ssrc\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))/gi;
/** The server skips a comment, such as the ones that Outlook writes. */
const COMMENT = /<!--[\s\S]*?-->/g;
/** The pictures that the server can host. `signature.py` `_DATA_IMAGE` is the
 *  same rule. */
const EMBEDDED = /^data:image\/[a-z0-9.+-]+;base64,/i;

/** How many different pictures the signature holds inside its text. */
export function embeddedImages(html: string | null | undefined): number {
  const found = new Set<string>();
  for (const m of (html ?? "").replace(COMMENT, "").matchAll(IMG_SRC)) {
    const src = (m[1] ?? m[2] ?? m[3] ?? "").trim();
    if (EMBEDDED.test(src)) found.add(src);
  }
  return found.size;
}

export const embeddedWords = (n: number): string =>
  n === 1 ? "One image in your signature may not show in Gmail."
    : `${n} images in your signature may not show in Gmail.`;

/** The answer of "Fix it". The server finds none when another window repaired
 *  the signature first. */
export const fixedWords = (n: number): string =>
  n ? "Your signature is repaired. Each picture has its own web address now."
    : "Your signature holds no picture inside its text now. Nothing changed.";

/** The owner accepted these numbers (SG-Q5). A logo gets the warning when 10%
 *  or more of it is clear and 50% or more of it is dark. */
export const DARK_LOGO = { clear: 0.1, dark: 0.5 } as const;

/** True when a dark mail app can hide this logo. A photo never gets it. */
export const isDarkLogo = (
  image: Pick<SignatureImage, "kind" | "clear_share" | "dark_share">,
): boolean =>
  image.kind === "logo" && image.clear_share >= DARK_LOGO.clear && image.dark_share >= DARK_LOGO.dark;

/** The long edge of the picture with the white background. The server stores
 *  480 px at most, so this loses nothing and keeps the upload small. */
export const WHITE_EDGE = 960;

/** The size of `width` x `height` inside `edge`. It never makes it larger. */
export function fitEdge(width: number, height: number, edge = WHITE_EDGE): [number, number] {
  const scale = Math.min(1, edge / Math.max(width, height, 1));
  return [Math.max(1, Math.round(width * scale)), Math.max(1, Math.round(height * scale))];
}

const newCanvas = () => document.createElement("canvas");

/** The member's own file on a white background, as a PNG. It reads the file and
 *  not the hosted picture, because the public address gives no page the right to
 *  read its pixels. */
export async function onWhite(
  file: File,
  open: (file: File) => Promise<ImageBitmap> = (f) => createImageBitmap(f),
  canvas: HTMLCanvasElement = newCanvas(),
): Promise<File> {
  const picture = await open(file);
  try {
    [canvas.width, canvas.height] = fitEdge(picture.width, picture.height);
    const draw = canvas.getContext("2d");
    if (!draw) throw new Error(NO_WHITE);
    draw.fillStyle = "white";
    draw.fillRect(0, 0, canvas.width, canvas.height);
    draw.drawImage(picture, 0, 0, canvas.width, canvas.height);
  } finally {
    picture.close();
  }
  const blob = await new Promise<Blob | null>((done) => canvas.toBlob(done, "image/png"));
  if (!blob) throw new Error(NO_WHITE);
  return new File([blob], `${file.name.replace(/\.[^.]*$/, "") || "logo"}-white.png`, { type: "image/png" });
}

export const NO_WHITE =
  "The white background was not added. Add it in a picture editor, then upload the logo again.";
