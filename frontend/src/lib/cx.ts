/** Joins class names, skipping false/empty ones: cx("a", isOn && "b"). */
export function cx(...parts: (string | false | null | undefined)[]) {
  return parts.filter(Boolean).join(" ");
}
