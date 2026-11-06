"use client";

import * as React from "react";
import { PhotoRequestScreen } from "@/components/brand/photo-request-screen";
import type { Shot } from "@/components/brand/types";
import {
  PrototypeAction,
  PrototypeStates,
  PrototypeSwitch,
} from "@/components/prototype/prototype-states";
import { useSimulatedUploads } from "@/app/prototype/simulated-uploads";

const CAP = 30;

type Request = {
  brandName: string;
  logo: string | null;
  colour: string | null;
  shots: Shot[];
  pin: string | null;
  expired: boolean;
  until: string;
};

// The photo request screen on simulated uploads and a local PIN check.
export function PhotoPage({
  request,
  sender,
  samples,
}: {
  request: Request | null;
  sender: { name: string; email: string };
  samples: string[];
}) {
  const [fail, setFail] = React.useState(false);
  const uploads = useSimulatedUploads("Couldn't send this photo.", () => {});
  const items = uploads.items;

  return (
    <PhotoRequestScreen
      request={request && { ...request, pinRequired: request.pin !== null }}
      gone={request?.expired ?? false}
      sender={sender}
      received={0}
      uploads={{
        items,
        add: (files) => {
          uploads.add(
            files.map((f) => ({ name: f.name, size: f.size, thumb: URL.createObjectURL(f) })),
            fail,
          );
          if (fail && files.length) setFail(false);
        },
        retry: uploads.retry,
        clear: () => uploads.clear(() => true),
      }}
      checkPin={async (pin) => (pin === request?.pin ? "ok" : "wrong")}
    >
      <PrototypeStates hint="Make the next photo fail to send, or fill the page close to the 30-photo cap.">
        <PrototypeSwitch label="Fail the next file" checked={fail} onChange={setFail} />
        <PrototypeAction
          disabled={items.length + 29 > CAP}
          onClick={() =>
            uploads.addDone(
              Array.from({ length: 29 }, (_, i) => ({
                name: `sample-${i + 1}.jpg`,
                size: 1_800_000,
                thumb: samples[i % samples.length],
              })),
            )
          }
        >
          Add 29 sample photos
        </PrototypeAction>
      </PrototypeStates>
    </PhotoRequestScreen>
  );
}
