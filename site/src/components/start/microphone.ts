"use client";

import { type RefObject, useCallback, useEffect, useRef, useState } from "react";

/**
 * `unasked`: the browser would ask the person first. `quiet`: it's open, and nobody has spoken yet. `refused`: the
 * person or the computer said no. `missing`: there's none. `unsafe`: the address isn't one where the browser allows it.
 */
export type MicrophoneState = "checking" | "unasked" | "quiet" | "heard" | "refused" | "missing" | "unsafe";

/** How loud somebody has to be to count as heard, where 1 is as loud as it gets. */
const HEARD = 0.04;

/** Check the microphone while `on`. It closes again when the page goes, or when another place is chosen. */
export function useMicrophone(on: boolean, meter: RefObject<HTMLElement | null>) {
  const [state, setState] = useState<MicrophoneState>("checking");
  const close = useRef<() => void>(() => undefined);

  const open = useCallback(async (): Promise<boolean> => {
    if (!navigator.mediaDevices) {
      setState("unsafe");
      return false;
    }
    close.current();
    let wanted = true;
    close.current = () => {
      wanted = false;
    };
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const context = new AudioContext();
      const stop = () => {
        wanted = false;
        for (const track of stream.getTracks()) track.stop();
        void context.close();
      };
      if (!wanted) {
        stop();
        return false;
      }
      close.current = stop;
      for (const track of stream.getTracks()) track.onended = () => wanted && setState("missing");
      const listener = new AnalyserNode(context, { fftSize: 1024 });
      new MediaStreamAudioSourceNode(context, { mediaStream: stream }).connect(listener);
      const samples = new Float32Array(listener.fftSize);
      let level = 0;
      const look = () => {
        if (!wanted) return;
        listener.getFloatTimeDomainData(samples);
        const loud = Math.sqrt(samples.reduce((sum, one) => sum + one * one, 0) / samples.length) * 4;
        level = Math.max(Math.min(1, loud), level * 0.92);
        if (meter.current) meter.current.style.transform = `scaleX(${level.toFixed(3)})`;
        if (level > HEARD) setState("heard");
        requestAnimationFrame(look);
      };
      setState("quiet");
      look();
      return true;
    } catch (problem) {
      const missing = problem instanceof DOMException && problem.name === "NotFoundError";
      if (wanted) setState(missing ? "missing" : "refused");
      return false;
    }
  }, [meter]);

  useEffect(() => {
    if (!on) return;
    let permission: PermissionStatus | null = null;
    let wanted = true;
    // It opens by itself only where the person has allowed it before, or allows it now in the address bar.
    const look = () => {
      if (!wanted || !permission) return;
      if (permission.state === "granted") void open();
      else setState(permission.state === "denied" ? "refused" : "unasked");
    };
    setState("checking");
    if (!navigator.mediaDevices) setState("unsafe");
    else {
      navigator.permissions.query({ name: "microphone" }).then(
        (found) => {
          permission = found;
          permission.onchange = look;
          look();
        },
        () => wanted && setState("unasked"), // a browser that can't say
      );
    }
    return () => {
      wanted = false;
      if (permission) permission.onchange = null;
      close.current();
    };
  }, [on, open]);

  return { state, open };
}
