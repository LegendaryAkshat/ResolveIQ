import { useEffect, useRef, useState, type ReactNode } from "react";
import { Check, Copy, X } from "lucide-react";
import type { Status } from "./data";

export function Badge({ status }: { status: Status }) {
  return (
    <span className="badge" data-status={status}>
      <i />
      {status}
    </span>
  );
}

export function Dialog({
  title,
  children,
  close,
}: {
  title: string;
  children: ReactNode;
  close: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-label={title}
      onCancel={(event) => {
        event.preventDefault();
        event.stopPropagation();
        close();
      }}
      onClick={(e) => {
        if (e.target === ref.current) close();
      }}
    >
      <div className="modal-body">
        <div className="line">
          <h2>{title}</h2>
          <button className="icon" aria-label="Close dialog" onClick={close}>
            <X />
          </button>
        </div>
        {children}
      </div>
    </dialog>
  );
}

export function CopyButton({
  text,
  label = "Copy reply",
}: {
  text: string;
  label?: string;
}) {
  const [state, setState] = useState(label);
  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setState("Copied");
    } catch {
      setState("Select the text to copy it manually");
    }
    setTimeout(() => setState(label), 2500);
  }
  return (
    <button className="icon" title={state} aria-label={state} onClick={copy}>
      {state === "Copied" ? <Check className="success" /> : <Copy />}
      {state !== label && (
        <span className="tip" role="status">
          {state}
        </span>
      )}
    </button>
  );
}
