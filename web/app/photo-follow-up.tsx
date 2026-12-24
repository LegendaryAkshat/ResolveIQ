import Image from "next/image";
import { useEffect, useState, type FormEvent } from "react";
import { LoaderCircle, ScanSearch, X } from "lucide-react";
import { api, casePhoto, loadSample, type Case } from "./data";
import { Attachment } from "./new-case";
import { Dialog } from "./shared";

export function PhotoFollowUp({
  item,
  close,
  done,
}: {
  item: Case;
  close: () => void;
  done: (updated: Case) => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const showExample = item.sample && item.finding.part === "AAR-FL-01";

  useEffect(
    () => () => {
      if (preview) URL.revokeObjectURL(preview);
    },
    [preview],
  );

  function select(next: File | null) {
    setError("");
    setFile(next);
    setPreview(next ? URL.createObjectURL(next) : "");
  }

  async function chooseExample() {
    setBusy(true);
    try {
      const photo = await loadSample("/inspection/snapped.webp");
      select(new File([photo], "chair.webp", { type: photo.type }));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!file || busy) return;
    const form = new FormData();
    form.set("version", String(item.version));
    form.set("photo", file);
    setBusy(true);
    setError("");
    try {
      done(
        await api<Case>(`cases/${item.id}/evidence`, {
          method: "POST",
          body: form,
        }),
      );
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  }

  return (
    <Dialog
      title="Add new photo"
      close={() => {
        if (!busy) close();
      }}
    >
      <form onSubmit={submit}>
        <p>
          Check the new photo for <strong>{item.order}</strong> against the
          catalog. Both photos will stay on the case.
        </p>
        <div className="photo-pair">
          <div className="photo-card">
            <Image
              src={casePhoto(item)}
              alt="Photo on file"
              width={240}
              height={154}
            />
            <strong>On file</strong>
          </div>
          {file ? (
            <div className="photo-card upload-field">
              <Image
                unoptimized
                src={preview}
                width={240}
                height={154}
                alt="New photo preview"
              />
              <strong>{file.name}</strong>
              <button
                type="button"
                className="remove-file"
                disabled={busy}
                aria-label="Remove new photo"
                onClick={() => select(null)}
              >
                <X />
              </button>
            </div>
          ) : (
            <Attachment
              name="photo"
              label="New product photo"
              description="PNG, JPEG or WebP · 4 MB max"
              accept="image/png,image/jpeg,image/webp"
              onSelect={select}
            />
          )}
        </div>
        {showExample && !file && (
          <button
            className="link"
            type="button"
            onClick={chooseExample}
            disabled={busy}
          >
            Use sample chair photo
          </button>
        )}
        <p className="helper">
          Rechecking keeps the verified invoice and original report date, and
          refreshes the draft reply. Only approval reserves stock.
        </p>
        {error && <p role="alert">{error}</p>}
        <button className="primary wide" disabled={busy || !file}>
          {busy ? <LoaderCircle className="spin" /> : <ScanSearch />}
          Recheck photo
        </button>
      </form>
    </Dialog>
  );
}
