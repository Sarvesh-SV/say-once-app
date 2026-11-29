import React, { useEffect, useRef, useState } from "react";
import { Mic, Pause, Play } from "lucide-react";

const DEFAULT_WAVEFORM = [
  0.28, 0.45, 0.72, 0.55, 0.85, 0.4, 0.65, 0.92, 0.5, 0.35, 0.78, 0.88, 0.45,
  0.62, 0.95, 0.58, 0.42, 0.76, 0.52, 0.84, 0.46, 0.68, 0.38, 0.56, 0.32, 0.24,
];

export async function extractWavMeta(
  blob: Blob
): Promise<{ durationSec: number; waveform: number[] }> {
  const barCount = 26;
  try {
    const buffer = await blob.arrayBuffer();
    if (buffer.byteLength <= 44) {
      return { durationSec: 0, waveform: DEFAULT_WAVEFORM };
    }
    const pcmBytes = buffer.byteLength - 44;
    const sampleCount = Math.floor(pcmBytes / 2);
    const samples = new Int16Array(buffer, 44, sampleCount);
    const durationSec = sampleCount / 16000;

    const bucketSize = Math.max(1, Math.floor(sampleCount / barCount));
    const peaks: number[] = [];
    let maxPeak = 1;

    for (let i = 0; i < barCount; i++) {
      const start = i * bucketSize;
      const end = Math.min(sampleCount, start + bucketSize);
      let peak = 0;
      const step = Math.max(1, Math.floor((end - start) / 48));
      for (let j = start; j < end; j += step) {
        const v = Math.abs(samples[j]);
        if (v > peak) peak = v;
      }
      peaks.push(peak);
      if (peak > maxPeak) maxPeak = peak;
    }

    const waveform = peaks.map((p) => {
      const norm = p / maxPeak;
      return Math.max(0.18, Math.min(1, 0.18 + norm * 0.82));
    });

    return { durationSec, waveform };
  } catch {
    const fallbackDuration = blob.size > 44 ? (blob.size - 44) / 32000 : 0;
    return { durationSec: fallbackDuration, waveform: DEFAULT_WAVEFORM };
  }
}

export function formatAudioTime(seconds: number): string {
  const safe = Math.max(0, Math.round(seconds));
  const mins = Math.floor(safe / 60);
  const secs = safe % 60;
  return `${mins}:${secs.toString().padStart(2, "0")}`;
}

interface Props {
  id: string;
  audioUrl: string;
  durationSec?: number;
  waveform?: number[];
  transcript?: string;
  pending?: boolean;
}

const AUDIO_PLAY_EVENT = "sayonce-audio-play";

export const VoiceMessageBubble: React.FC<Props> = ({
  id,
  audioUrl,
  durationSec = 0,
  waveform,
  transcript,
  pending = false,
}) => {
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const [playing, setPlaying] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [metaDuration, setMetaDuration] = useState(durationSec);
  const [playbackRate, setPlaybackRate] = useState<1 | 1.5 | 2>(1);

  const bars = waveform && waveform.length > 0 ? waveform : DEFAULT_WAVEFORM;
  const effectiveDuration =
    metaDuration > 0 && Number.isFinite(metaDuration) ? metaDuration : durationSec;
  const progress =
    effectiveDuration > 0 ? Math.min(1, currentTime / effectiveDuration) : 0;

  useEffect(() => {
    const handleOtherPlay = (ev: Event) => {
      const detail = (ev as CustomEvent<string>).detail;
      if (detail !== id && audioRef.current && !audioRef.current.paused) {
        audioRef.current.pause();
        setPlaying(false);
      }
    };
    window.addEventListener(AUDIO_PLAY_EVENT, handleOtherPlay);
    return () => window.removeEventListener(AUDIO_PLAY_EVENT, handleOtherPlay);
  }, [id]);

  useEffect(() => {
    if (audioRef.current) {
      audioRef.current.playbackRate = playbackRate;
    }
  }, [playbackRate]);

  const togglePlay = async () => {
    const audio = audioRef.current;
    if (!audio) return;
    if (playing) {
      audio.pause();
      setPlaying(false);
      return;
    }
    window.dispatchEvent(new CustomEvent(AUDIO_PLAY_EVENT, { detail: id }));
    try {
      await audio.play();
      setPlaying(true);
    } catch {
      setPlaying(false);
    }
  };

  const handleSeek = (e: React.MouseEvent<HTMLDivElement>) => {
    const audio = audioRef.current;
    if (!audio || effectiveDuration <= 0) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const ratio = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
    const nextTime = ratio * effectiveDuration;
    audio.currentTime = nextTime;
    setCurrentTime(nextTime);
  };

  const cycleRate = () => {
    setPlaybackRate((prev) => (prev === 1 ? 1.5 : prev === 1.5 ? 2 : 1));
  };

  return (
    <div className="min-w-[232px] sm:min-w-[264px] select-none">
      <audio
        ref={audioRef}
        src={audioUrl}
        preload="metadata"
        onLoadedMetadata={(e) => {
          const d = e.currentTarget.duration;
          if (Number.isFinite(d) && d > 0) setMetaDuration(d);
        }}
        onTimeUpdate={(e) => setCurrentTime(e.currentTarget.currentTime)}
        onEnded={() => {
          setPlaying(false);
          setCurrentTime(0);
        }}
      />

      <div className="flex items-center gap-2.5">
        <button
          type="button"
          onClick={togglePlay}
          aria-label={playing ? "Pause voice message" : "Play voice message"}
          className="w-10 h-10 rounded-full bg-[#1A73E8] hover:bg-[#1557B0] text-white flex items-center justify-center shrink-0 shadow-xs transition active:scale-95"
        >
          {playing ? (
            <Pause className="w-4 h-4 fill-current" />
          ) : (
            <Play className="w-4 h-4 fill-current ml-0.5" />
          )}
        </button>

        {/* Interactive WhatsApp-style waveform scrubber */}
        <div
          role="slider"
          aria-label="Audio playback progress"
          aria-valuemin={0}
          aria-valuemax={Math.round(effectiveDuration)}
          aria-valuenow={Math.round(currentTime)}
          tabIndex={0}
          onClick={handleSeek}
          className="relative flex-1 flex items-center justify-between gap-[2.5px] h-8 cursor-pointer py-1"
        >
          {bars.map((amp, idx) => {
            const barPos = (idx + 0.5) / bars.length;
            const isPlayed = progress > 0 && barPos <= progress;
            return (
              <span
                key={idx}
                style={{ height: `${Math.round(amp * 24)}px` }}
                className={`w-[3px] rounded-full transition-colors ${
                  isPlayed ? "bg-[#0B57D0]" : "bg-[#9BBDF9]"
                }`}
              />
            );
          })}
          <span
            style={{ left: `calc(${progress * 100}% - 5px)` }}
            className="pointer-events-none absolute w-2.5 h-2.5 rounded-full bg-[#0B57D0] shadow-xs ring-2 ring-[#E8F0FE]"
          />
        </div>

        <button
          type="button"
          onClick={cycleRate}
          aria-label="Change playback speed"
          className="px-2 py-0.5 rounded-full bg-[#D3E3FD] hover:bg-[#C2D7FA] text-[#041E49] text-[10px] font-bold shrink-0 transition"
        >
          {playbackRate}x
        </button>
      </div>

      <div className="mt-1 flex items-center justify-between text-[11px] text-[#3B5998]">
        <span className="inline-flex items-center gap-1 font-medium tabular-nums">
          <Mic className="w-3 h-3 text-[#0B57D0]" />
          {playing || currentTime > 0
            ? formatAudioTime(currentTime)
            : formatAudioTime(effectiveDuration)}
        </span>
        {pending && <span className="text-[10px] font-semibold animate-pulse">Transcribing...</span>}
      </div>

      {transcript && transcript !== "[Voice]" && (
        <p className="mt-1.5 pt-1.5 border-t border-[#D3E3FD] text-[11.5px] text-[#1E3A5F] font-normal leading-snug">
          “{transcript}”
        </p>
      )}
    </div>
  );
};
