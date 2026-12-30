/**
 * A small DOM for a test that must press a control (BRAIN-5f-2). Vitest runs in
 * node here, and the repo has no DOM package. `react-dom/client` runs on this one,
 * so the real state, the real keys and the real focus effects of a component run.
 *
 * ⚠️ Import this file BEFORE any import of React DOM: React looks for `window` once,
 * as it loads. It holds only what React and the shared controls ask for. It has no
 * layout: every box is 100 by 20. A look needs a browser (`visual-review`).
 */

type Listener = (event: MiniEvent) => void;

export class MiniEvent {
  target: MiniNode | null = null;
  currentTarget: unknown = null;
  defaultPrevented = false;
  stopped = false;
  cancelBubble = false;
  timeStamp = Date.now();
  button = 0;
  constructor(readonly type: string, props: object = {}) {
    Object.assign(this, props);
  }
  preventDefault() { this.defaultPrevented = true; }
  stopPropagation() { this.stopped = true; }
}

class MiniTarget {
  private heard = new Map<string, Set<Listener>>();
  addEventListener(type: string, fn: Listener, how?: boolean | { capture?: boolean }) {
    const key = `${type}:${typeof how === "object" ? !!how.capture : !!how}`;
    this.heard.set(key, (this.heard.get(key) ?? new Set()).add(fn));
  }
  removeEventListener(type: string, fn: Listener, how?: boolean | { capture?: boolean }) {
    this.heard.get(`${type}:${typeof how === "object" ? !!how.capture : !!how}`)?.delete(fn);
  }
  hear(event: MiniEvent, capture: boolean) {
    event.currentTarget = this;
    for (const fn of [...(this.heard.get(`${event.type}:${capture}`) ?? [])]) fn.call(this, event);
  }
}

export class MiniNode extends MiniTarget {
  parentNode: MiniNode | null = null;
  childNodes: MiniNode[] = [];
  nodeValue: string | null = null;
  constructor(readonly nodeType: number, readonly nodeName: string) { super(); }
  get ownerDocument(): MiniDocument { return miniDocument; }
  get parentElement(): MiniElement | null { return this.parentNode instanceof MiniElement ? this.parentNode : null; }
  get firstChild(): MiniNode | null { return this.childNodes[0] ?? null; }
  get lastChild(): MiniNode | null { return this.childNodes.at(-1) ?? null; }
  get nextSibling(): MiniNode | null { const all = this.parentNode?.childNodes ?? []; return all[all.indexOf(this) + 1] ?? null; }
  get children(): MiniElement[] { return this.childNodes.filter((c): c is MiniElement => c instanceof MiniElement); }
  get isConnected(): boolean { return miniDocument.contains(this); }
  get textContent(): string { return this.nodeType === 3 ? this.nodeValue ?? "" : this.childNodes.map((c) => c.textContent).join(""); }
  set textContent(text: string) {
    for (const c of [...this.childNodes]) this.removeChild(c);
    if (text) this.appendChild(miniDocument.createTextNode(text));
  }
  contains(node: unknown): boolean {
    for (let at = node as MiniNode | null; at; at = at.parentNode) if (at === this) return true;
    return false;
  }
  appendChild(node: MiniNode) { return this.insertBefore(node, null); }
  insertBefore(node: MiniNode, before: MiniNode | null) {
    // A move keeps the focus here. A browser drops it, so a test must not lean on that.
    if (node.parentNode) node.parentNode.childNodes = node.parentNode.childNodes.filter((c) => c !== node);
    const at = before ? this.childNodes.indexOf(before) : this.childNodes.length;
    this.childNodes.splice(at, 0, node);
    node.parentNode = this;
    return node;
  }
  removeChild(node: MiniNode) {
    // As in a browser: a control that leaves the page loses the focus to the body.
    if (node.contains(miniDocument.activeElement)) miniDocument.activeElement = miniDocument.body;
    this.childNodes = this.childNodes.filter((c) => c !== node);
    node.parentNode = null;
    return node;
  }
  /** This node and each one above it. */
  private line(): MiniNode[] { return [this, ...(this.parentNode?.line() ?? [])]; }
  dispatchEvent(event: MiniEvent): boolean {
    event.target = this;
    const path: MiniTarget[] = [...this.line(), miniWindow];
    for (const at of [...path].reverse()) if (!event.stopped) at.hear(event, true);
    for (const at of path) if (!event.stopped) at.hear(event, false);
    return !event.defaultPrevented;
  }
}

/** One selector: a tag, `[a]`, `[a="v"]` and `:not(…)` of these, with a comma between two selectors. */
function matches(el: MiniElement, selector: string): boolean {
  return selector.split(", ").some((one) => {
    const nots = [...one.matchAll(/:not\((.*?)\)/g)].map((m) => m[1]);
    const rest = one.replace(/:not\(.*?\)/g, "");
    if (/[\s>:.#]/.test(rest.replace(/\[[^\]]*\]/g, ""))) throw new Error(`miniDom reads no selector like ${one}`);
    const tag = /^[a-z]+/.exec(rest)?.[0];
    if (tag && el.localName !== tag) return false;
    const has = [...rest.matchAll(/\[([\w-]+)(?:="?([^"\]]*)"?)?\]/g)]
      .every(([, name, value]) => el.hasAttribute(name) && (value === undefined || el.getAttribute(name) === value));
    return has && !nots.some((n) => matches(el, n));
  });
}

export class MiniElement extends MiniNode {
  attributes = new Map<string, string>();
  style: Record<string, unknown> = { setProperty() {} };
  namespaceURI = "http://www.w3.org/1999/xhtml";
  scrollLeft = 0;
  scrollTop = 0;
  private typed = "";
  private ticked = false;
  readonly localName: string;
  constructor(tag: string) { super(1, tag.toUpperCase()); this.localName = tag; }
  get tagName() { return this.nodeName; }
  /** As in a browser, an input with no type is a text field. React reads it to hear the typing. */
  get type() { return this.getAttribute("type") ?? (this.localName === "input" ? "text" : ""); }
  set type(v: string) { this.setAttribute("type", v); }
  get id() { return this.getAttribute("id") ?? ""; }
  get disabled() { return this.hasAttribute("disabled"); }
  get tabIndex() {
    const own = this.getAttribute("tabindex");
    return own === null ? (["button", "input", "a", "select", "textarea"].includes(this.localName) ? 0 : -1) : Number(own);
  }
  get value() { return this.typed; }
  set value(v: string) { this.typed = String(v); }
  get checked() { return this.ticked; }
  set checked(v: boolean) { this.ticked = !!v; }
  setAttribute(name: string, value: unknown) { this.attributes.set(name.toLowerCase(), String(value)); }
  getAttribute(name: string) { return this.attributes.get(name.toLowerCase()) ?? null; }
  hasAttribute(name: string) { return this.attributes.has(name.toLowerCase()); }
  removeAttribute(name: string) { this.attributes.delete(name.toLowerCase()); }
  getBoundingClientRect() { return { left: 0, top: 0, right: 100, bottom: 20, width: 100, height: 20 }; }
  getClientRects() { return this.isConnected ? [this.getBoundingClientRect()] : []; }
  scrollIntoView() {}
  /** A press: it takes the focus, it turns a tick box over, and it clicks. */
  press() {
    this.focus();
    if (this.type === "checkbox") Object.getOwnPropertyDescriptor(MiniElement.prototype, "checked")!.set!.call(this, !this.checked);
    this.dispatchEvent(new MiniEvent("click"));
  }
  /** Type *text* over the value. The setter of the class is the one that React does not watch. */
  enter(text: string) {
    Object.getOwnPropertyDescriptor(MiniElement.prototype, "value")!.set!.call(this, text);
    this.dispatchEvent(new MiniEvent("input"));
  }
  focus() { if (this.isConnected && !this.disabled) miniDocument.activeElement = this; }
  blur() { miniDocument.activeElement = miniDocument.body; }
  querySelectorAll(selector: string): MiniElement[] {
    if (selector.startsWith(":scope > ")) return this.children.filter((c) => matches(c, selector.slice(9)));
    return this.childNodes.flatMap((c) => (c instanceof MiniElement ? [...(matches(c, selector) ? [c] : []), ...c.querySelectorAll(selector)] : []));
  }
  querySelector(selector: string) { return this.querySelectorAll(selector)[0] ?? null; }
  closest(selector: string): MiniElement | null {
    return matches(this, selector) ? this : this.parentElement?.closest(selector) ?? null;
  }
}

export class MiniDocument extends MiniNode {
  documentElement = null as unknown as MiniElement;
  body = null as unknown as MiniElement;
  activeElement = null as unknown as MiniElement;
  /** React asks if the document knows the event. Without it, React listens as for an old browser. */
  oninput = null;
  constructor() { super(9, "#document"); }
  get defaultView() { return miniWindow; }
  createElement(tag: string) { return new MiniElement(tag); }
  createElementNS(ns: string, tag: string) { const el = new MiniElement(tag); el.namespaceURI = ns; return el; }
  createTextNode(text: string) { const n = new MiniNode(3, "#text"); n.nodeValue = text; return n; }
  createComment() { return new MiniNode(8, "#comment"); }
  getElementById(id: string) { return this.documentElement.querySelector(`[id="${id}"]`); }
  querySelector(selector: string) { return this.documentElement.querySelector(selector); }
  querySelectorAll(selector: string) { return this.documentElement.querySelectorAll(selector); }
}

const miniWindow = new MiniTarget();
export const miniDocument = new MiniDocument();
miniDocument.documentElement = new MiniElement("html");
miniDocument.appendChild(miniDocument.documentElement);
miniDocument.body = new MiniElement("body");
miniDocument.documentElement.appendChild(miniDocument.body);
miniDocument.activeElement = miniDocument.body;

class NoFrame {}
// Node 21 has a `navigator` of its own, and node 20 has none.
if (typeof navigator === "undefined") Object.defineProperty(globalThis, "navigator", { value: { userAgent: "node" }, configurable: true });
Object.assign(miniWindow, {
  document: miniDocument, innerWidth: 1440, innerHeight: 900, HTMLElement: MiniElement, HTMLIFrameElement: NoFrame,
  setTimeout, clearTimeout, getSelection: () => null,
  matchMedia: () => ({ matches: false, addEventListener() {}, removeEventListener() {} }),
});
Object.assign(globalThis, {
  window: miniWindow, document: miniDocument, HTMLElement: MiniElement, Element: MiniElement, Node: MiniNode, IS_REACT_ACT_ENVIRONMENT: true,
});
