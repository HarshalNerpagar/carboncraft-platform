"use client";

import { useRef, useCallback, useState } from "react";
import { m, AnimatePresence } from "framer-motion";

interface FileUploadProps {
  files: File[];
  onFilesChange: (files: File[]) => void;
  maxFiles?: number;
  accept?: string;
  label?: string;
  helpText?: string;
}

export default function FileUpload({
  files,
  onFilesChange,
  maxFiles = 5,
  accept = "image/*",
  label = "Reference Images",
  helpText = "PNG, JPG, WEBP",
}: FileUploadProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [error, setError] = useState<string | null>(null);

  const handleFileChange = useCallback(
    (event: React.ChangeEvent<HTMLInputElement>) => {
      const selectedFiles = Array.from(event.target.files || []);
      if (selectedFiles.length > maxFiles) {
        setError(`Maximum ${maxFiles} files allowed`);
        return;
      }
      setError(null);
      onFilesChange(selectedFiles);
    },
    [maxFiles, onFilesChange]
  );

  const removeFile = useCallback(
    (index: number) => {
      const newFiles = files.filter((_, i) => i !== index);
      onFilesChange(newFiles);
    },
    [files, onFilesChange]
  );

  const handleDrop = useCallback(
    (event: React.DragEvent) => {
      event.preventDefault();
      const droppedFiles = Array.from(event.dataTransfer.files);
      if (droppedFiles.length > maxFiles) {
        setError(`Maximum ${maxFiles} files allowed`);
        return;
      }
      setError(null);
      onFilesChange(droppedFiles);
    },
    [maxFiles, onFilesChange]
  );

  const handleDragOver = useCallback((event: React.DragEvent) => {
    event.preventDefault();
  }, []);

  return (
    <div>
      <label className="block text-white font-ui font-semibold mb-2 sm:mb-3 text-sm sm:text-base">
        {label} (Optional, Max {maxFiles})
      </label>

      <div
        className="border-2 border-dashed border-gray-700 rounded-xl p-4 sm:p-6 text-center hover:border-[#20c8a4] focus:border-[#20c8a4] focus:outline-none transition cursor-pointer"
        role="button"
        tabIndex={0}
        onClick={() => inputRef.current?.click()}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            inputRef.current?.click();
          }
        }}
        onDrop={handleDrop}
        onDragOver={handleDragOver}
      >
        <input
          ref={inputRef}
          type="file"
          accept={accept}
          multiple
          onChange={handleFileChange}
          className="hidden"
        />
        <div className="text-3xl sm:text-4xl mb-1.5 sm:mb-2">📸</div>
        <p className="text-gray-400 font-body text-xs sm:text-sm mb-0.5 sm:mb-1">
          Click or drag to upload files
        </p>
        <p className="text-gray-600 font-body text-[10px] sm:text-xs">
          {helpText} (Max {maxFiles} files)
        </p>
      </div>

      {/* Error Message */}
      {error && (
        <p className="text-red-400 text-sm mt-2 font-body" role="alert">
          {error}
        </p>
      )}

      {/* File Preview */}
      <AnimatePresence>
        {files.length > 0 && (
          <m.div
            initial={{ opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: "auto" }}
            exit={{ opacity: 0, height: 0 }}
            className="mt-3 space-y-2"
          >
            {files.map((file, idx) => (
              <m.div
                key={`${file.name}-${idx}`}
                initial={{ opacity: 0, x: -10 }}
                animate={{ opacity: 1, x: 0 }}
                exit={{ opacity: 0, x: 10 }}
                className="flex items-center justify-between bg-[#20c8a4]/10 border border-[#20c8a4]/30 rounded-lg px-3 py-2"
              >
                <div className="flex items-center gap-2 min-w-0">
                  <span className="text-lg">
                    {file.type.startsWith("image/") ? "🖼️" : "📄"}
                  </span>
                  <span className="text-sm text-[#20c8a4] truncate">
                    {file.name}
                  </span>
                  <span className="text-xs text-gray-500">
                    ({(file.size / 1024).toFixed(1)} KB)
                  </span>
                </div>
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    removeFile(idx);
                  }}
                  className="text-gray-400 hover:text-red-400 transition-colors p-1"
                >
                  <svg
                    className="w-4 h-4"
                    fill="none"
                    stroke="currentColor"
                    viewBox="0 0 24 24"
                  >
                    <path
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      strokeWidth={2}
                      d="M6 18L18 6M6 6l12 12"
                    />
                  </svg>
                </button>
              </m.div>
            ))}
          </m.div>
        )}
      </AnimatePresence>
    </div>
  );
}
