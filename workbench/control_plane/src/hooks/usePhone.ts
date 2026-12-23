"use client";

import { useEffect, useState } from "react";

/** True below 640 px, the width where the outline takes the place of the canvas. */
export function usePhone(): boolean {
  const [phone, setPhone] = useState(false);
  useEffect(() => {
    const mql = window.matchMedia("(max-width: 639px)");
    const sync = () => setPhone(mql.matches);
    sync();
    mql.addEventListener("change", sync);
    return () => mql.removeEventListener("change", sync);
  }, []);
  return phone;
}
