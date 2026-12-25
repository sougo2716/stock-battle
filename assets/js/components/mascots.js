/**
 * Refined kawaii vector mascots for Sogo (polar bear) & Rico (bunny).
 * Clean geometry, unclipped viewBox headroom, and reactive battle moods:
 *   - 'win': golden crown + happy arc eyes + star sparkle
 *   - 'chase': focused brows + spirit flame badge
 *   - 'tie': calm friendly eyes
 */
export function renderMascot(playerId, { mood = 'tie', size = 28 } = {}) {
  const isSogo = playerId === 'sogo';
  const crown =
    mood === 'win'
      ? `<g transform="translate(21.5, 2.2) rotate(7)">
           <path d="M2 9.5 L0.4 2.2 L5.5 5.8 L9.2 0.4 L13 5.8 L18.2 2.2 L16.5 9.5 Z" fill="#FBBF24" stroke="#B45309" stroke-width="1.35" stroke-linejoin="round"/>
         </g>`
      : '';

  const sparkle =
    mood === 'win'
      ? `<path d="M40.5 16.5 L41.8 19.5 L44.8 20.8 L41.8 22.1 L40.5 25.1 L39.2 22.1 L36.2 20.8 L39.2 19.5 Z" fill="#F59E0B"/>`
      : '';

  const spiritBadge =
    mood === 'chase'
      ? `<circle cx="40" cy="14.5" r="5.4" fill="#FFF1F2" stroke="#F43F5E" stroke-width="1.2"/>
         <path d="M40 11.1 C41.7 12.6 42.3 14.2 41.5 15.6 C41 16.5 40 16.9 39 16.4 C37.9 15.8 38 14 39.2 12.6 C39.5 12.2 39.8 11.7 40 11.1 Z" fill="#E11D48"/>`
      : '';

  const eyes =
    mood === 'win'
      ? `<path d="M16.6 26.4 Q18.6 24 20.6 26.4" fill="none" stroke="#0F172A" stroke-width="1.95" stroke-linecap="round"/>
         <path d="M27.4 26.4 Q29.4 24 31.4 26.4" fill="none" stroke="#0F172A" stroke-width="1.95" stroke-linecap="round"/>`
      : mood === 'chase'
        ? `<circle cx="18.6" cy="26.8" r="1.95" fill="#0F172A"/>
           <circle cx="29.4" cy="26.8" r="1.95" fill="#0F172A"/>
           <path d="M16.2 23 L20.6 24.4" stroke="#0F172A" stroke-width="1.65" stroke-linecap="round"/>
           <path d="M31.8 23 L27.4 24.4" stroke="#0F172A" stroke-width="1.65" stroke-linecap="round"/>`
        : `<circle cx="18.6" cy="26.3" r="1.95" fill="#0F172A"/>
           <circle cx="29.4" cy="26.3" r="1.95" fill="#0F172A"/>
           <circle cx="19.2" cy="25.7" r="0.55" fill="#FFFFFF"/>
           <circle cx="30" cy="25.7" r="0.55" fill="#FFFFFF"/>`;

  if (isSogo) {
    return `
      <span class="mascot-wrap" aria-hidden="true">
        <svg width="${size}" height="${size}" viewBox="0 0 48 48">
          <circle cx="13" cy="14.5" r="5.8" fill="#BAE6FD" stroke="#0284C7" stroke-width="1.6"/>
          <circle cx="13" cy="14.5" r="2.8" fill="#E0F2FE"/>
          <circle cx="35" cy="14.5" r="5.8" fill="#BAE6FD" stroke="#0284C7" stroke-width="1.6"/>
          <circle cx="35" cy="14.5" r="2.8" fill="#E0F2FE"/>
          <rect x="8" y="12.5" width="32" height="28.5" rx="14.2" fill="#E0F2FE" stroke="#0284C7" stroke-width="1.75"/>
          <ellipse cx="14.2" cy="30.3" rx="3.1" ry="1.85" fill="#F9A8D4" opacity="0.65"/>
          <ellipse cx="33.8" cy="30.3" rx="3.1" ry="1.85" fill="#F9A8D4" opacity="0.65"/>
          ${eyes}
          <ellipse cx="24" cy="29.8" rx="4.2" ry="3.1" fill="#FFFFFF"/>
          <circle cx="24" cy="28.9" r="1.35" fill="#0F172A"/>
          <path d="M22.3 31.4 Q24 32.9 25.7 31.4" fill="none" stroke="#0F172A" stroke-width="1.45" stroke-linecap="round"/>
          ${crown}
          ${sparkle}
          ${spiritBadge}
        </svg>
      </span>
    `;
  }

  return `
    <span class="mascot-wrap" aria-hidden="true">
      <svg width="${size}" height="${size}" viewBox="0 0 48 48">
        <ellipse cx="17.2" cy="11.6" rx="4.2" ry="9.2" transform="rotate(-9 17.2 11.6)" fill="#FCE7F3" stroke="#DB2777" stroke-width="1.6"/>
        <ellipse cx="17.2" cy="12" rx="2" ry="5.3" transform="rotate(-9 17.2 12)" fill="#F9A8D4"/>
        <ellipse cx="30.8" cy="11.6" rx="4.2" ry="9.2" transform="rotate(9 30.8 11.6)" fill="#FCE7F3" stroke="#DB2777" stroke-width="1.6"/>
        <ellipse cx="30.8" cy="12" rx="2" ry="5.3" transform="rotate(9 30.8 12)" fill="#F9A8D4"/>
        <rect x="8.5" y="14.5" width="31" height="26.5" rx="13.2" fill="#FCE7F3" stroke="#DB2777" stroke-width="1.75"/>
        <ellipse cx="14.6" cy="30.8" rx="3.1" ry="1.85" fill="#FDA4AF" opacity="0.7"/>
        <ellipse cx="33.4" cy="30.8" rx="3.1" ry="1.85" fill="#FDA4AF" opacity="0.7"/>
        ${eyes}
        <circle cx="24" cy="29.1" r="1.35" fill="#DB2777"/>
        <path d="M22.3 31.3 Q24 32.8 25.7 31.3" fill="none" stroke="#0F172A" stroke-width="1.45" stroke-linecap="round"/>
        ${crown}
        ${sparkle}
        ${spiritBadge}
      </svg>
    </span>
  `;
}
