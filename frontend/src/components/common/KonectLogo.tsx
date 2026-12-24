import React from "react";

interface KonectLogoProps {
  size?: "sm" | "md" | "lg";
  /** Renders the logo inside a subtle frosted glass badge so dark & light strokes stay high-contrast on any background */
  badge?: boolean;
  roundedFull?: boolean;
  className?: string;
}

const SIZE_MAP = {
  sm: { box: "h-7 w-7", img: "h-5 w-5" },
  md: { box: "h-9 w-9", img: "h-6 w-6" },
  lg: { box: "h-11 w-11", img: "h-8 w-8" },
};

export const KonectLogo: React.FC<KonectLogoProps> = ({
  size = "md",
  badge = true,
  roundedFull = false,
  className = "",
}) => {
  const dims = SIZE_MAP[size];

  if (!badge) {
    return (
      <img
        src="/logo.png"
        alt="Konect.US"
        className={`${dims.img} object-contain shrink-0 drop-shadow-[0_2px_8px_rgba(219,76,138,0.28)] dark:drop-shadow-[0_2px_10px_rgba(244,114,182,0.45)] ${className}`}
      />
    );
  }

  return (
    <div
      className={`${dims.box} shrink-0 flex items-center justify-center ${
        roundedFull ? "rounded-full" : "rounded-xl"
      } bg-white/90 dark:bg-white/[0.12] border border-black/[0.07] dark:border-white/20 shadow-sm dark:shadow-[0_0_16px_-4px_rgba(219,76,138,0.45)] backdrop-blur-md ${className}`}
    >
      <img
        src="/logo.png"
        alt="Konect.US"
        className={`${dims.img} object-contain drop-shadow-[0_1px_3px_rgba(0,0,0,0.08)] dark:brightness-110 dark:saturate-110`}
      />
    </div>
  );
};
