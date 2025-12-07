"use client";

import { useState, useRef, useCallback, useEffect } from "react";
import { m, AnimatePresence } from "framer-motion";

interface AudioRecorderProps {
  audioFile: File | null;
  onAudioChange: (file: File | null) => void;
}

export default function AudioRecorder({
  audioFile,
  onAudioChange,
}: AudioRecorderProps) {
  const [isRecording, setIsRecording] = useState(false);
  const [recordingTime, setRecordingTime] = useState(0);
  const [permissionDenied, setPermissionDenied] = useState(false);

  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const audioInputRef = useRef<HTMLInputElement>(null);
  const recordingIntervalRef = useRef<NodeJS.Timeout | null>(null);
  const audioChunksRef = useRef<Blob[]>([]);

  const formatTime = useCallback((seconds: number) => {
    const mins = Math.floor(seconds / 60);
    const secs = seconds % 60;
    return `${mins}:${secs.toString().padStart(2, "0")}`;
  }, []);

  const startRecording = useCallback(async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const mediaRecorder = new MediaRecorder(stream);
      mediaRecorderRef.current = mediaRecorder;
      audioChunksRef.current = [];

      mediaRecorder.ondataavailable = (e) => {
        if (e.data.size > 0) {
          audioChunksRef.current.push(e.data);
        }
      };

      mediaRecorder.onstop = () => {
        const audioBlob = new Blob(audioChunksRef.current, {
          type: "audio/wav",
        });
        const audioFile = new File([audioBlob], "voice-recording.wav", {
          type: "audio/wav",
        });
        onAudioChange(audioFile);
        stream.getTracks().forEach((track) => track.stop());
      };

      mediaRecorder.start();
      setIsRecording(true);
      setRecordingTime(0);
      setPermissionDenied(false);

      recordingIntervalRef.current = setInterval(() => {
        setRecordingTime((prev) => prev + 1);
      }, 1000);
    } catch (error) {
      console.error("Error starting recording:", error);
      setPermissionDenied(true);
    }
  }, [onAudioChange]);

  const stopRecording = useCallback(() => {
    if (mediaRecorderRef.current && isRecording) {
      mediaRecorderRef.current.stop();
      setIsRecording(false);
      if (recordingIntervalRef.current) {
        clearInterval(recordingIntervalRef.current);
      }
    }
  }, [isRecording]);

  const handleAudioUpload = useCallback(
    (event: React.ChangeEvent<HTMLInputElement>) => {
      const file = event.target.files?.[0];
      if (file) {
        onAudioChange(file);
      }
    },
    [onAudioChange]
  );

  const clearAudio = useCallback(() => {
    onAudioChange(null);
  }, [onAudioChange]);

  // Cleanup on unmount
  useEffect(() => {
    return () => {
      if (recordingIntervalRef.current) {
        clearInterval(recordingIntervalRef.current);
      }
      if (mediaRecorderRef.current && isRecording) {
        mediaRecorderRef.current.stop();
      }
    };
  }, [isRecording]);

  return (
    <div>
      <label className="block text-white font-ui font-semibold mb-2 sm:mb-3 text-sm sm:text-base">
        Voice Requirements (Optional)
      </label>

      {permissionDenied && (
        <div className="mb-3 p-3 bg-red-500/10 border border-red-500/30 rounded-lg text-red-400 text-sm">
          Microphone access denied. Please check your browser permissions or
          upload an audio file instead.
        </div>
      )}

      <div className="grid grid-cols-2 gap-2 sm:gap-3">
        {/* Record Audio */}
        <button
          type="button"
          onClick={isRecording ? stopRecording : startRecording}
          className={`p-3 sm:p-4 rounded-xl border-2 font-ui font-medium transition-all ${
            isRecording
              ? "border-red-500 bg-red-500/10 text-red-500"
              : "border-gray-700 text-white hover:border-[#DDBE64]"
          }`}
        >
          {isRecording ? (
            <>
              <div className="text-xl sm:text-2xl mb-1">
                <m.span
                  animate={{ scale: [1, 1.2, 1] }}
                  transition={{ repeat: Infinity, duration: 1 }}
                >
                  ⏸️
                </m.span>
              </div>
              <div className="text-xs sm:text-sm">
                Recording... {formatTime(recordingTime)}
              </div>
            </>
          ) : (
            <>
              <div className="text-xl sm:text-2xl mb-1">🎤</div>
              <div className="text-xs sm:text-sm">Record Audio</div>
            </>
          )}
        </button>

        {/* Upload Audio */}
        <button
          type="button"
          onClick={() => audioInputRef.current?.click()}
          className="p-3 sm:p-4 rounded-xl border-2 border-gray-700 text-white font-ui font-medium hover:border-[#DDBE64] transition-all"
        >
          <input
            ref={audioInputRef}
            type="file"
            accept="audio/*"
            onChange={handleAudioUpload}
            className="hidden"
          />
          <div className="text-xl sm:text-2xl mb-1">📎</div>
          <div className="text-xs sm:text-sm">Upload Audio</div>
        </button>
      </div>

      {/* Audio File Preview */}
      <AnimatePresence>
        {audioFile && (
          <m.div
            initial={{ opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: "auto" }}
            exit={{ opacity: 0, height: 0 }}
            className="mt-3"
          >
            <div className="flex items-center justify-between bg-green-500/10 border border-green-500/30 rounded-lg px-3 py-2">
              <div className="flex items-center gap-2">
                <span className="text-lg">🎵</span>
                <span className="text-sm text-green-400 truncate">
                  {audioFile.name}
                </span>
                <span className="text-xs text-gray-500">
                  ({(audioFile.size / 1024).toFixed(1)} KB)
                </span>
              </div>
              <button
                type="button"
                onClick={clearAudio}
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
            </div>
          </m.div>
        )}
      </AnimatePresence>
    </div>
  );
}
