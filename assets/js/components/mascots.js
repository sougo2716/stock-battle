/**
 * Minimal kawaii flat-vector mascots for Sogo (pastel polar bear) & Rico (pastel bunny).
 * Supports reactive moods: 'win' (crown + smiling eyes), 'chase' (determined eyes + flame), 'tie'.
 */
export function renderMascot(playerId, { mood = 'tie', size = 28 } = {}) {
  const isSogo = playerId === 'sogo';
  const crown =
    mood === 'win'
      ? `<g transform="translate(22, 1) rotate(8)">
           <path d="M2 10 L0 2 L5.5 6 L9.5 0 L13.5 6 L19 2 L17 10 Z" fill="#FBBF24" stroke="#D97706" stroke-width="1.3" stroke-linejoin="round"/>
         </g>`
      : '';

  const sparkle =
    mood === 'win'
      ? `<path d="M40 16 L41.5 19.5 L45 21 L41.5 22.5 L40 26 L38.5 22.5 L35 21 L38.5 19.5 Z" fill="#F59E0B"/>`
      : '';

  const spiritBadge =
    mood === 'chase'
      ? `<circle cx="40" cy="14" r="5.5" fill="#FFF1F2" stroke="#FB7185" stroke-width="1.2"/>
         <path d="M40 10.6 C41.8 12.2 42.4 13.8 41.6 15.2 C41.1 16.1 40 16.5 39 16 C37.8 15.4 37.9 13.6 39.2 12.2 C39.5 11.8 39.8 11.2 40 10.6 Z" fill="#F43F5E"/>`
      : '';

  const eyes =
    mood === 'win'
      ? `<path d="M16.5 26 Q18.5 23.6 20.5 26" fill="none" stroke="#2A2438" stroke-width="2" stroke-linecap="round"/>
         <path d="M27.5 26 Q29.5 23.6 31.5 26" fill="none" stroke="#2A2438" stroke-width="2" stroke-linecap="round"/>`
      : mood === 'chase'
        ? `<circle cx="18.5" cy="26.5" r="2" fill="#2A2438"/>
           <circle cx="29.5" cy="26.5" r="2" fill="#2A2438"/>
           <path d="M16 22.5 L20.5 24" stroke="#2A2438" stroke-width="1.7" stroke-linecap="round"/>
           <path d="M32 22.5 L27.5 24" stroke="#2A2438" stroke-width="1.7" stroke-linecap="round"/>`
        : `<circle cx="18.5" cy="26" r="2" fill="#2A2438"/>
           <circle cx="29.5" cy="26" r="2" fill="#2A2438"/>`;

  if (isSogo) {
    // Pastel Polar Bear
    return `
      <span class="mascot-wrap" aria-hidden="true">
        <svg width="${size}" height="${size}" viewBox="0 0 48 48">
          <circle cx="13" cy="14" r="6" fill="#BAE6FD" stroke="#0EA5E9" stroke-width="1.6"/>
          <circle cx="13" cy="14" r="3" fill="#E0F2FE"/>
          <circle cx="35" cy="14" r="6" fill="#BAE6FD" stroke="#0EA5E9" stroke-width="1.6"/>
          <circle cx="35" cy="14" r="3" fill="#E0F2FE"/>
          <rect x="8" y="12" width="32" height="29" rx="14.5" fill="#E0F2FE" stroke="#0EA5E9" stroke-width="1.8"/>
          <ellipse cx="14" cy="30" rx="3.2" ry="2" fill="#FBCFE8" opacity="0.85"/>
          <ellipse cx="34" cy="30" rx="3.2" ry="2" fill="#FBCFE8" opacity="0.85"/>
          ${eyes}
          <ellipse cx="24" cy="29.5" rx="4.2" ry="3.2" fill="#FFFFFF"/>
          <circle cx="24" cy="28.7" r="1.4" fill="#2A2438"/>
          <path d="M22.2 31.2 Q24 32.8 25.8 31.2" fill="none" stroke="#2A2438" stroke-width="1.5" stroke-linecap="round"/>
          ${crown}
          ${sparkle}
          ${spiritBadge}
        </svg>
      </span>
    `;
  }

  // Pastel Bunny (Rico)
  return `
    <span class="mascot-wrap" aria-hidden="true">
      <svg width="${size}" height="${size}" viewBox="0 0 48 48">
        <ellipse cx="17" cy="11" rx="4.3" ry="9.5" transform="rotate(-10 17 11)" fill="#FCE7F3" stroke="#EC4899" stroke-width="1.6"/>
        <ellipse cx="17" cy="11.5" rx="2.1" ry="5.5" transform="rotate(-10 17 11.5)" fill="#F9A8D4"/>
        <ellipse cx="31" cy="11" rx="4.3" ry="9.5" transform="rotate(10 31 11)" fill="#FCE7F3" stroke="#EC4899" stroke-width="1.6"/>
        <ellipse cx="31" cy="11.5" rx="2.1" ry="5.5" transform="rotate(10 31 11.5)" fill="#F9A8D4"/>
        <rect x="8.5" y="14" width="31" height="27" rx="13.5" fill="#FCE7F3" stroke="#EC4899" stroke-width="1.8"/>
        <ellipse cx="14.5" cy="30.5" rx="3.3" ry="2" fill="#FDA4AF" opacity="0.75"/>
        <ellipse cx="33.5" cy="30.5" rx="3.3" ry="2" fill="#FDA4AF" opacity="0.75"/>
        ${eyes}
        <circle cx="24" cy="28.8" r="1.4" fill="#EC4899"/>
        <path d="M22.2 31 Q24 32.6 25.8 31" fill="none" stroke="#2A2438" stroke-width="1.5" stroke-linecap="round"/>
        ${crown}
        ${sparkle}
        ${spiritBadge}
      </svg>
    </span>
  `;
}
