import React, { useEffect, useRef, useState } from "react";
import { Check, X } from "lucide-react";

interface InlineTitleEditorProps {
  value: string;
  onSave: (nextTitle: string) => Promise<void> | void;
  onCancel: () => void;
  inputClassName?: string;
  maxLength?: number;
}

export const InlineTitleEditor: React.FC<InlineTitleEditorProps> = ({
  value,
  onSave,
  onCancel,
  inputClassName = "min-w-0 flex-1 rounded-lg glass-subtle px-2 py-0.5 text-xs font-semibold text-[var(--text-primary)] outline-none ring-1 ring-[#e15a56]/40",
  maxLength = 200,
}) => {
  const [draft, setDraft] = useState(value);
  const [saving, setSaving] = useState(false);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const doneRef = useRef(false);

  useEffect(() => {
    inputRef.current?.focus();
    inputRef.current?.select();
  }, []);

  const cancel = () => {
    if (doneRef.current || saving) return;
    doneRef.current = true;
    onCancel();
  };

  const commit = async () => {
    if (doneRef.current || saving) return;
    const clean = draft.trim();
    if (!clean || clean === value.trim()) {
      doneRef.current = true;
      onCancel();
      return;
    }
    doneRef.current = true;
    setSaving(true);
    try {
      await onSave(clean);
    } catch {
      doneRef.current = false;
      setSaving(false);
      inputRef.current?.focus();
    }
  };

  return (
    <div
      className="flex min-w-0 flex-1 items-center gap-1"
      onClick={(e) => e.stopPropagation()}
      onKeyDown={(e) => e.stopPropagation()}
    >
      <input
        ref={inputRef}
        type="text"
        value={draft}
        maxLength={maxLength}
        disabled={saving}
        onChange={(e) => setDraft(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            void commit();
          } else if (e.key === "Escape") {
            e.preventDefault();
            cancel();
          }
        }}
        onBlur={() => {
          void commit();
        }}
        aria-label="Edit chat name"
        className={inputClassName}
      />
      <button
        type="button"
        onMouseDown={(e) => e.preventDefault()}
        onClick={() => void commit()}
        disabled={saving}
        className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-emerald-500/15 text-emerald-500 hover:bg-emerald-500/25 disabled:opacity-40 transition"
        title="Save name"
        aria-label="Save name"
      >
        <Check className="h-3.5 w-3.5" />
      </button>
      <button
        type="button"
        onMouseDown={(e) => e.preventDefault()}
        onClick={cancel}
        disabled={saving}
        className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-[var(--text-muted)] hover:bg-black/10 dark:hover:bg-white/10 disabled:opacity-40 transition"
        title="Cancel"
        aria-label="Cancel rename"
      >
        <X className="h-3.5 w-3.5" />
      </button>
    </div>
  );
};
