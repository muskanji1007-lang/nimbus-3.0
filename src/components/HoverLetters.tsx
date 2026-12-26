interface HoverLettersProps {
  text: string;
  className?: string;
  variant?: "hero" | "heading";
}

/**
 * Pure CSS per-letter outline & cyan glow hover effect matching CCC's EVENTS
 * heading: individual letters stay stationary while lighting up on hover.
 */
export function HoverLetters({
  text,
  className = "",
  variant = "heading",
}: HoverLettersProps) {
  const words = text.split(" ");
  const letterClass =
    variant === "hero" ? "hover-letter-hero" : "hover-letter-heading";

  return (
    <span
      aria-label={text}
      className={`inline-flex flex-wrap items-baseline ${className}`}
    >
      {words.map((word, wordIdx) => (
        <span
          key={`${word}-${wordIdx}`}
          aria-hidden="true"
          className="inline-flex whitespace-nowrap"
        >
          {Array.from(word).map((char, charIdx) => (
            <span
              key={`${wordIdx}-${charIdx}`}
              className={`${letterClass} cursor-default select-none`}
            >
              {char}
            </span>
          ))}
          {wordIdx < words.length - 1 && (
            <span className="inline-block w-[0.32em]">&nbsp;</span>
          )}
        </span>
      ))}
    </span>
  );
}
