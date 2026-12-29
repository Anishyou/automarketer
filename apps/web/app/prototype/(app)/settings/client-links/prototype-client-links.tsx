"use client";

import * as React from "react";
import { addDays } from "date-fns";
import { PrototypeShow, PrototypeStates } from "@/components/prototype/prototype-states";
import { ClientLinksSettings, type ClientLink } from "@/components/settings/client-links-settings";

type Show = "links" | "none";

// The shared screen on fixtures: creating and removing change this list only.
export function PrototypeClientLinks({
  links: initial,
  now,
  timezone,
}: {
  links: ClientLink[];
  now: string;
  timezone: string;
}) {
  const [show, setShow] = React.useState<Show>("links");
  const [links, setLinks] = React.useState(initial);
  return (
    <>
      <ClientLinksSettings
        brandName="Nori Kitchen"
        links={links}
        timezone={timezone}
        now={now}
        onCreate={async (name, days) => {
          const made: ClientLink = {
            id: `cl-new-${links.length}`,
            name,
            url: initial[0].url,
            expiresAt: addDays(new Date(now), days).toISOString(),
            lastOpenedAt: null,
          };
          setLinks([made, ...links]);
          return made;
        }}
        onRemove={async (link) => {
          setLinks((all) => all.filter((l) => l.id !== link.id));
          return true;
        }}
      />
      <PrototypeStates hint="See the list, or the page before the first link.">
        <PrototypeShow
          value={show}
          options={[
            { value: "links", label: "2 links" },
            { value: "none", label: "No links" },
          ]}
          onChange={(v) => {
            setShow(v);
            setLinks(v === "none" ? [] : initial);
          }}
        />
      </PrototypeStates>
    </>
  );
}
