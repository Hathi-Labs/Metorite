// "Edit place" changes nothing by itself (CRX rung 11a, fix round B2).
//
// The runner has no DOM, so this test runs the effects of the editor with a
// small hook runtime: `useState`, `useRef` and `useEffect` keep their slots in
// call order, each effect runs after a render, and the fake timers run the
// wait of the PIN box. The lookup is a fake. The shared select is a plain
// stand-in, because the real one listens to the document.
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const hooks = vi.hoisted(() => ({
  slots: [] as unknown[],
  at: 0,
  effects: [] as Array<() => void | (() => void)>,
}));

vi.mock("react", async (orig) => {
  const real = await orig<typeof import("react")>();
  return {
    ...real,
    useState: (init: unknown) => {
      const k = hooks.at++;
      if (!(k in hooks.slots)) hooks.slots[k] = typeof init === "function" ? (init as () => unknown)() : init;
      const set = (next: unknown) => {
        hooks.slots[k] = typeof next === "function" ? (next as (v: unknown) => unknown)(hooks.slots[k]) : next;
      };
      return [hooks.slots[k], set];
    },
    useRef: (init: unknown) => {
      const k = hooks.at++;
      if (!(k in hooks.slots)) hooks.slots[k] = { current: init };
      return hooks.slots[k];
    },
    useEffect: (fn: () => void | (() => void), deps?: unknown[]) => {
      const k = hooks.at++;
      const before = hooks.slots[k] as unknown[] | undefined;
      if (!before || !deps || deps.some((d, j) => !Object.is(d, before[j]))) {
        hooks.slots[k] = deps ?? [];
        hooks.effects.push(fn);
      }
    },
    useId: () => "place",
  };
});

/** The handlers of the inputs, selects and buttons of the last render, by their role. */
const handlers = vi.hoisted(() => ({
  inputs: {} as Record<string, (event: { target: { value: string } }) => void>,
  selects: {} as Record<string, (value: string) => void>,
  buttons: {} as Record<string, { onClick?: () => void; disabled?: boolean }>,
}));

vi.mock("@/components/ui/SelectButton", async () => {
  const { createElement: h } = await vi.importActual<typeof import("react")>("react");
  return {
    default: (props: { label: string; value: string; onChange: (value: string) => void }) => {
      handlers.selects[props.label] = props.onChange;
      return h("output", { "data-select": props.label }, props.value);
    },
  };
});

vi.mock("@/components/ui/Input", async () => {
  const { createElement: h } = await vi.importActual<typeof import("react")>("react");
  const Input = (props: Record<string, unknown>) => {
    const key = String(props.autoComplete ?? props["aria-labelledby"] ?? "input");
    handlers.inputs[key] = props.onChange as (event: { target: { value: string } }) => void;
    return h("input", { value: props.value as string, readOnly: true, "data-key": key });
  };
  return { Input, default: Input };
});

vi.mock("@/components/ui/Button", async () => {
  const { createElement: h } = await vi.importActual<typeof import("react")>("react");
  return {
    default: (props: { children?: unknown; onClick?: () => void; disabled?: boolean }) => {
      handlers.buttons[String(props.children)] = { onClick: props.onClick, disabled: props.disabled };
      return h("button", { disabled: props.disabled }, props.children as string);
    },
  };
});

const lookupPin = vi.hoisted(() => vi.fn());
vi.mock("../lib/api", async (orig) => ({
  ...(await orig<typeof import("../lib/api")>()),
  lookupPin,
}));

// The create form reads the flag and the layout of its org: here, on and none.
vi.mock("../lib/useCrmMode", async (orig) => ({
  ...(await orig<typeof import("../lib/useCrmMode")>()),
  useFieldLayout: () => ({ layout: null, error: null, loading: false }),
  usePlacesFlag: () => true,
  useSourceLabels: () => null,
}));
vi.mock("../lib/modeContext", async (orig) => ({
  ...(await orig<typeof import("../lib/modeContext")>()),
  useCrmModeValue: () => "native",
}));

import { CrmError } from "../lib/api";
import { QuickCreateForm } from "./QuickCreateModal";
import RecordPlace from "./RecordPlace";

/** One render, then each effect that it asked for. */
function render(element: ReturnType<typeof createElement>): string {
  hooks.at = 0;
  hooks.effects = [];
  const html = renderToStaticMarkup(element);
  for (const effect of hooks.effects) effect();
  return html;
}

/** Mount, run the effects and the timers of the PIN box, and render again. */
async function mount(record: Record<string, unknown>, onPatch = vi.fn()): Promise<string> {
  hooks.slots = [];
  const element = createElement(RecordPlace, {
    entity: "leads",
    record,
    saving: false,
    startEditing: true,
    onPatch,
  });
  render(element);
  await vi.advanceTimersByTimeAsync(1000);
  render(element);
  return render(element);
}

const TYPED_LEH = {
  id: "1",
  place: {
    country_code: "IN",
    state_code: "LA",
    state_name: "Ladakh",
    district: "Leh",
    city: "Leh",
    pin: "194101",
    lat: 34.165,
    lng: 77.584,
    precision: "pin",
    source: "typed",
  },
};

const WHITEFIELD = {
  id: "2",
  place: {
    country_code: "IN",
    state_code: "KA",
    state_name: "Karnataka",
    district: "Bengaluru Urban",
    city: "Whitefield",
    pin: "560066",
    lat: 12.97,
    lng: 77.75,
    precision: "pin",
    source: "pin",
  },
};

/** A lookup that would overwrite the city, if the editor asked it. */
const OTHER_PLACE = {
  place: {
    pin: "560066",
    district: "Bengaluru Urban",
    state_name: "Karnataka",
    state_code: "KA",
    country_code: "IN",
    city: "Bengaluru",
    lat: 12.97,
    lng: 77.59,
  },
};

describe("Edit place on a stored place (fix round B2)", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    lookupPin.mockReset();
    lookupPin.mockResolvedValue(OTHER_PLACE);
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("asks no lookup on mount, keeps the typed city, and Save waits for an edit", async () => {
    const onPatch = vi.fn();
    const html = await mount(TYPED_LEH, onPatch);
    expect(lookupPin).not.toHaveBeenCalled();
    expect(html).toContain('value="Leh"');
    expect(html).toContain('value="194101"');
    expect(html).toMatch(/<button[^>]*disabled=""[^>]*>Save place<\/button>/);
    expect(onPatch).not.toHaveBeenCalled();
  });

  it("keeps a city that a PIN place holds, such as Whitefield on 560066", async () => {
    const html = await mount(WHITEFIELD);
    expect(lookupPin).not.toHaveBeenCalled();
    expect(html).toContain('value="Whitefield"');
    expect(html).not.toContain('value="Bengaluru"');
    expect(html).toMatch(/<button[^>]*disabled=""[^>]*>Save place<\/button>/);
  });
});


describe("a save sends what the editor shows (fix round 3, B2 gap)", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    lookupPin.mockReset();
    lookupPin.mockResolvedValue(OTHER_PLACE);
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("keeps a typed city beside a new PIN, and sends it as typed", async () => {
    const onPatch = vi.fn(async () => true);
    const record = {
      id: "3",
      place: { ...TYPED_LEH.place, state_code: "KA", state_name: "Karnataka", district: null,
               city: "Whitefield", pin: null, lat: null, lng: null, precision: "city" },
    };
    hooks.slots = [];
    const element = createElement(RecordPlace, {
      entity: "leads", record, saving: false, startEditing: true, onPatch,
    });
    render(element);
    // The member types the PIN, and the editor asks its lookup.
    handlers.inputs["postal-code"]({ target: { value: "560066" } });
    render(element);
    await vi.advanceTimersByTimeAsync(1000);
    render(element);
    const html = render(element);
    expect(lookupPin).toHaveBeenCalledTimes(1);
    expect(html).toContain('value="Whitefield"');
    expect(handlers.buttons["Save place"].disabled).toBeFalsy();
    handlers.buttons["Save place"].onClick?.();
    expect(onPatch).toHaveBeenCalledWith({
      place: { country_code: "IN", state_name: "Karnataka", city: "Whitefield", pin: "560066" },
    });
  });
});


describe("Save waits for the lookup of a typed PIN (fix round 4)", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    lookupPin.mockReset();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  /** The member types *pin* over a stored place, and the PIN box asks. */
  async function typePin(pin: string): Promise<string> {
    hooks.slots = [];
    const element = createElement(RecordPlace, {
      entity: "leads", record: TYPED_LEH, saving: false, startEditing: true, onPatch: vi.fn(),
    });
    render(element);
    handlers.inputs["postal-code"]({ target: { value: pin } });
    render(element);
    await vi.advanceTimersByTimeAsync(1000);
    // The effects of the answer, then the `onReady` of the group, then the page.
    render(element);
    render(element);
    return render(element);
  }

  it("keeps Save off while the lookup runs", async () => {
    lookupPin.mockReturnValue(new Promise(() => undefined));
    const html = await typePin("560066");
    expect(lookupPin).toHaveBeenCalledTimes(1);
    expect(html).toContain("Looking up PIN 560066");
    expect(handlers.buttons["Save place"].disabled).toBe(true);
  });

  it("keeps Save off after the lookup refuses the PIN", async () => {
    lookupPin.mockRejectedValue(new CrmError("We do not know the PIN code 999999.", 422, "pin_unknown"));
    const html = await typePin("999999");
    expect(lookupPin).toHaveBeenCalledTimes(1);
    expect(html).toContain("We do not know the PIN code 999999.");
    expect(handlers.buttons["Save place"].disabled).toBe(true);
  });
});


describe("the create form sends what it shows (fix round 4)", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    lookupPin.mockReset();
    lookupPin.mockResolvedValue(OTHER_PLACE);
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("sends India for a state picked with no country, and leaves the empty PIN out", async () => {
    const onCreate = vi.fn();
    hooks.slots = [];
    const element = createElement(QuickCreateForm, {
      entity: "leads", saving: false, onClose: vi.fn(), onCreate,
    });
    render(element);
    handlers.selects["State"]("Karnataka");
    render(element);
    handlers.inputs["address-level2"]({ target: { value: "Mysuru" } });
    render(element);
    handlers.buttons["Create"].onClick?.();
    expect(lookupPin).not.toHaveBeenCalled();
    expect(onCreate).toHaveBeenCalledWith({
      place: { country_code: "IN", state_name: "Karnataka", city: "Mysuru" },
    });
  });

  it("sends a city cleared beside a PIN as null, so the PIN does not fill it", async () => {
    const onCreate = vi.fn();
    hooks.slots = [];
    const element = createElement(QuickCreateForm, {
      entity: "leads", saving: false, onClose: vi.fn(), onCreate,
    });
    render(element);
    handlers.inputs["postal-code"]({ target: { value: "560066" } });
    render(element);
    await vi.advanceTimersByTimeAsync(1000);
    render(element);
    expect(render(element)).toContain('value="Bengaluru"');
    // The member clears the city that the PIN filled.
    handlers.inputs["address-level2"]({ target: { value: "" } });
    render(element);
    render(element);
    expect(handlers.buttons["Create"].disabled).toBeFalsy();
    handlers.buttons["Create"].onClick?.();
    expect(onCreate).toHaveBeenCalledWith({
      place: { country_code: "IN", state_name: "Karnataka", city: null, pin: "560066" },
    });
  });
});
