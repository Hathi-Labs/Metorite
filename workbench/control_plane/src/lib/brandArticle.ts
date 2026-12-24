/** AROH-3b: the product name with its article, "a Metorite" or "an Aroh". */
import { productName } from "@/lib/brand";

export function aProduct(): string {
  const name = productName();
  return `${/^[aeiou]/i.test(name) ? "an" : "a"} ${name}`;
}
