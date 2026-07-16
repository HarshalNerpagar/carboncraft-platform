"use client";
// components/custom/ImageUploader.tsx — the custom-brief reference uploader (owner 2026-07-16:
// "the customer can upload the design they want ... four to five images").
// Controlled: the parent (CustomStudio) owns the File[] so it can upload them at book time.
// Tap-to-pick or drag-drop, up to MAX_CUSTOM_IMAGES, JPG/PNG/WEBP/PDF, per-file size cap.
// Object-URL previews are created and revoked in an effect so nothing leaks. English only.
import { useEffect, useRef, useState, type ChangeEvent, type DragEvent } from "react";
import { cn } from "@/lib/cn";
import { UploadIcon, ImageIcon, TrashIcon } from "@/components/ui";
import { MAX_CUSTOM_IMAGES, MAX_CUSTOM_IMAGE_BYTES } from "@/lib/constants";

const ACCEPT = "image/png,image/jpeg,image/webp,image/heic,image/heif,application/pdf";
const ACCEPT_RE = /^(image\/(png|jpe?g|webp|heic|heif)|application\/pdf)$/i;
const MB = 1024 * 1024;

export interface ImageUploaderProps {
  files: File[];
  onChange: (files: File[]) => void;
  max?: number;
}

function sizeLabel(bytes: number): string {
  return bytes >= MB ? `${(bytes / MB).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

export function ImageUploader({ files, onChange, max = MAX_CUSTOM_IMAGES }: ImageUploaderProps) {
  const [error, setError] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  // Preview URLs mirror `files`; recreated whenever files change and revoked on cleanup.
  const [previews, setPreviews] = useState<string[]>([]);
  useEffect(() => {
    const urls = files.map((f) => (f.type === "application/pdf" ? "" : URL.createObjectURL(f)));
    // eslint-disable-next-line react-hooks/set-state-in-effect -- object-URL lifecycle must live in an effect (create now, revoke on cleanup)
    setPreviews(urls);
    return () => urls.forEach((u) => u && URL.revokeObjectURL(u));
  }, [files]);

  function addFiles(incoming: FileList | File[]) {
    setError(null);
    const room = max - files.length;
    if (room <= 0) {
      setError(`You can attach up to ${max} files.`);
      return;
    }
    const accepted: File[] = [];
    let skipped = false;
    for (const f of Array.from(incoming)) {
      if (accepted.length >= room) {
        skipped = true;
        break;
      }
      if (!ACCEPT_RE.test(f.type)) {
        setError("Use JPG, PNG, WEBP or PDF files.");
        continue;
      }
      if (f.size > MAX_CUSTOM_IMAGE_BYTES) {
        setError(`Each file must be under ${Math.round(MAX_CUSTOM_IMAGE_BYTES / MB)} MB.`);
        continue;
      }
      accepted.push(f);
    }
    if (skipped) setError(`You can attach up to ${max} files. Extra files were skipped.`);
    if (accepted.length) onChange([...files, ...accepted]);
  }

  function onInput(e: ChangeEvent<HTMLInputElement>) {
    if (e.target.files) addFiles(e.target.files);
    e.target.value = ""; // let the same file be re-picked after removal
  }

  function remove(index: number) {
    setError(null);
    onChange(files.filter((_, i) => i !== index));
  }

  function onDrop(e: DragEvent) {
    e.preventDefault();
    setDragging(false);
    if (e.dataTransfer.files?.length) addFiles(e.dataTransfer.files);
  }

  const full = files.length >= max;

  return (
    <div>
      <button
        type="button"
        onClick={() => inputRef.current?.click()}
        onDragOver={(e) => {
          e.preventDefault();
          if (!full) setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        disabled={full}
        aria-label="Upload reference images"
        className={cn(
          "flex w-full flex-col items-center justify-center gap-2 rounded-[var(--radius-card)] border border-dashed px-5 py-8 text-center transition-colors",
          full
            ? "cursor-not-allowed border-steel-light bg-paper opacity-60"
            : dragging
              ? "border-ink bg-paper"
              : "border-steel bg-surface hover:border-ink hover:bg-paper",
        )}
      >
        <span className="flex h-11 w-11 items-center justify-center rounded-full bg-paper text-ink">
          <UploadIcon size={22} />
        </span>
        <span className="font-semibold text-ink">
          {full ? `That's ${max} files` : "Tap to upload, or drop files here"}
        </span>
        <span className="text-sm text-text-muted">
          JPG, PNG, WEBP or PDF · up to {Math.round(MAX_CUSTOM_IMAGE_BYTES / MB)} MB each
        </span>
      </button>

      <input
        ref={inputRef}
        type="file"
        accept={ACCEPT}
        multiple
        onChange={onInput}
        className="sr-only"
        tabIndex={-1}
      />

      {error && (
        <p role="alert" className="mt-2 text-sm text-error">
          {error}
        </p>
      )}

      {files.length > 0 && (
        <ul className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-3">
          {files.map((f, i) => (
            <li
              key={`${f.name}-${f.size}-${i}`}
              className="relative overflow-hidden rounded-[var(--radius-input)] border border-steel-light bg-paper"
            >
              <div className="grid aspect-[4/3] place-items-center overflow-hidden bg-surface">
                {previews[i] ? (
                  // eslint-disable-next-line @next/next/no-img-element -- local object-URL preview, not a remote asset
                  <img src={previews[i]} alt={f.name} className="h-full w-full object-cover" />
                ) : (
                  <span className="flex flex-col items-center gap-1 text-text-muted">
                    <ImageIcon size={22} />
                    <span className="text-xs font-mono uppercase">PDF</span>
                  </span>
                )}
              </div>
              <div className="flex items-center justify-between gap-2 px-2 py-1.5">
                <span className="min-w-0 flex-1 truncate text-xs text-text-muted" title={f.name}>
                  {f.name}
                </span>
                <span className="shrink-0 text-[11px] text-steel">{sizeLabel(f.size)}</span>
              </div>
              <button
                type="button"
                onClick={() => remove(i)}
                aria-label={`Remove ${f.name}`}
                className="absolute right-1.5 top-1.5 grid h-7 w-7 place-items-center rounded-full bg-ink/85 text-paper backdrop-blur transition-colors hover:bg-ink"
              >
                <TrashIcon size={15} />
              </button>
            </li>
          ))}
        </ul>
      )}

      <p className="mt-2 text-right text-xs text-text-muted">
        {files.length}/{max} attached
      </p>
    </div>
  );
}
