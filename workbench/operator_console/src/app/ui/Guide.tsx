"use client";

import { useState } from "react";

import { GUIDE } from "@/lib/nav";
import { IconButton } from "./Button";
import { Drawer } from "./Drawer";
import { Icon } from "./Icon";
import s from "./ui.module.css";

/** "How it fits": the path from a customer to a vendor, in six steps. */
export default function Guide() {
  const [open, setOpen] = useState(false);
  return (
    <>
      <IconButton icon="help" label="How it fits" onClick={() => setOpen(true)} />
      {open && (
        <Drawer title="How it fits" onClose={() => setOpen(false)}>
          <ol className={s.flow}>
            {GUIDE.map((g) => (
              <li key={g.name}>
                <i>
                  <Icon name={g.icon} />
                </i>
                <div>
                  <a href={g.href}>{g.name}</a>
                  <span>{g.says}</span>
                </div>
              </li>
            ))}
          </ol>
        </Drawer>
      )}
    </>
  );
}
