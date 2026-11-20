// The Chicago flag star from public/favicon.svg, inlined so it can be sized
// in `em` (scales with the heading beside it) and colored with `currentColor`
// (matches --red exactly, rather than that file's own slightly different red).
// Purely decorative next to text that already says "Chicago Crime" — hidden
// from screen readers rather than announced a second time.
//
// viewBox is cropped tight to the star's own points (source path's bounds are
// x:15-85, y:18-98 inside a padded 0-100 square) — matching Chicago's own
// lockup spec, where the star's height fills the same "X" box as the
// wordmark's cap-height, not a box with extra margin baked in.
export function ChicagoStar({ className }: { className?: string }) {
  return (
    <svg viewBox="15 18 70 80" className={className} aria-hidden="true" focusable="false">
      <path
        d="M50 18L58 45L85 38L65 58L85 78L58 71L50 98L42 71L15 78L35 58L15 38L42 45L50 18Z"
        fill="currentColor"
      />
    </svg>
  )
}
