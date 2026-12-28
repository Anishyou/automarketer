"use client";

import * as React from "react";
import { PrototypeShow, PrototypeStates } from "@/components/prototype/prototype-states";
import { ApiKeysSettings } from "@/components/settings/api-keys-settings";
import type { ApiKey, Role } from "@/components/settings/types";

type Show = "keys" | "none" | "created";

// The shared screen on fixtures: creating and revoking change this list only.
export function PrototypeApiKeys({
  keys: initial,
  secret,
  now,
  timezone,
  me,
}: {
  keys: ApiKey[];
  secret: string; // what the next created key "is"
  now: string;
  timezone: string;
  me: string;
}) {
  const [show, setShow] = React.useState<Show>("keys");
  const [keys, setKeys] = React.useState(initial);

  const add = (list: ApiKey[], name: string, role: Role) => {
    const key: ApiKey = {
      id: `key-${list.length + 1}`,
      name,
      prefix: secret.slice(0, 12),
      role,
      createdAt: now,
      createdBy: me,
      lastUsedAt: null,
    };
    setKeys([key, ...list]);
    return key.id;
  };

  return (
    <>
      <ApiKeysSettings
        key={show}
        keys={keys}
        timezone={timezone}
        created={show === "created" ? { id: `key-${initial.length + 1}`, secret } : undefined}
        onCreate={async (name, role) => ({ id: add(keys, name, role), secret })}
        onRevoke={async (key) => {
          setKeys((list) => list.filter((k) => k.id !== key.id));
          return true;
        }}
      />
      <PrototypeStates hint="See the keys list, the empty state, or the moment right after a key is created.">
        <PrototypeShow
          value={show}
          options={[
            { value: "keys", label: "2 keys" },
            { value: "none", label: "No keys" },
            { value: "created", label: "Key just created" },
          ]}
          onChange={(v) => {
            // After the layer closes, so the dialog isn't dismissed with it.
            setTimeout(() => {
              if (v === "created") add(initial, "Booking system", "editor");
              else setKeys(v === "none" ? [] : initial);
              setShow(v);
            });
          }}
        />
      </PrototypeStates>
    </>
  );
}
