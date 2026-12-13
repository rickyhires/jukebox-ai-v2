// Original vector artwork for the first-run directory panel.
export default function Landscape() {
  return (
    <svg
      className="landscape"
      aria-hidden="true"
      viewBox="0 0 720 154"
      preserveAspectRatio="xMaxYMax slice"
    >
      <defs>
        <linearGradient id="sky" x2="0" y2="1">
          <stop stopColor="#e4e1ff" />
          <stop offset=".62" stopColor="#f9edff" />
          <stop offset="1" stopColor="#ffdfd5" />
        </linearGradient>
        <linearGradient id="fade">
          <stop stopColor="#f3f0ff" />
          <stop offset=".46" stopColor="#f3f0ff" stopOpacity="0" />
        </linearGradient>
        <linearGradient id="ridge" x1=".3" x2=".85" y2="1">
          <stop stopColor="#ab91fa" />
          <stop offset="1" stopColor="#7866d2" />
        </linearGradient>
        <linearGradient id="land" x2=".94" y2=".34">
          <stop stopColor="#9b7be5" />
          <stop offset="1" stopColor="#50379c" />
        </linearGradient>
        <linearGradient id="sun" x2=".3" y2="1">
          <stop stopColor="#fff4ca" />
          <stop offset="1" stopColor="#ffbd8e" />
        </linearGradient>
        <path
          id="pine"
          d="M0 0 -3 11 -1 10 -5 17 -2 16 -7 25 -3 24 -8 32 -1 31 -1 35 1 35 1 31 8 32 3 24 7 25 2 16 5 17 1 10 3 11Z"
        />
        <path id="cloud" d="M0 0Q2-5 11-4C13-15 31-18 36-7Q49-10 52 0Z" />
      </defs>
      <path fill="url(#sky)" d="M0 0H720V154H0z" />
      <circle cx="489" cy="75" r="43" fill="#fff" opacity=".22" />
      <circle cx="489" cy="75" r="33" fill="url(#sun)" />
      <g fill="white" opacity=".8">
        <use href="#cloud" transform="translate(319 47) scale(.85)" />
        <use href="#cloud" transform="translate(584 30) scale(.68)" />
        <use href="#cloud" transform="translate(414 72) scale(.65)" />
        <use href="#cloud" transform="translate(222 81) scale(.55)" />
      </g>
      <path
        fill="#d8c8fb"
        d="M0 105L184 98 239 83 277 96 327 79 356 91 413 64 451 86 470 82 491 90 554 58 590 80 653 55 720 98V154H0Z"
      />
      <path
        fill="#bca9f6"
        d="M150 130L263 92 293 97 353 67 409 94 451 108 500 93 530 97 643 45 720 74V154H150Z"
      />
      <path
        fill="url(#ridge)"
        d="M354 128L417 111 475 104 518 84 552 78 623 44 632 45 665 29 689 39 720 55V154H354Z"
      />
      <path fill="#cfc1ff" d="M520 111L613 61 665 29 639 56 633 68 609 87Z" />
      <path
        fill="#f6f1ff"
        d="M588 61L623 44 632 45 665 29 714 52 680 43 686 50 654 40 639 56 632 49 615 55 621 50Z"
      />
      <path
        fill="#a38be7"
        d="M112 130L217 111 243 100 277 101 318 83 346 94 373 96 440 120 720 144V154H115Z"
      />
      <path fill="#e4d6ff" d="M261 110L318 83 297 101Z" />
      <path fill="#c5c3ff" d="M290 116H720V154H290Z" />
      <path
        fill="#fff0e6"
        d="M403 116H600L515 119 557 121 440 122 509 124 480 126 385 128 473 130 414 134 531 138 369 146 462 154H229L432 134 348 127 452 121Z"
      />
      <path fill="#8161cc" d="M110 90C250 69 296 114 457 118L377 126 299 138 194 143Z" />
      <path fill="#6e58c7" d="M720 60C641 61 606 101 557 107L466 116H720Z" />
      {Array.from({ length: 39 }, (_, i) => (
        <use
          key={i}
          href="#pine"
          fill="#6e58c7"
          transform={`translate(${524 + i * 5.4} ${109 - i * 1.22 - (i % 5) * 2}) scale(${0.2 + (i % 5) * 0.09})`}
        />
      ))}
      <path fill="url(#land)" d="M320 154C436 143 536 137 585 116S674 86 720 69V154Z" />
      <path fill="#a38ae8" d="M0 109C192 62 327 134 397 139L306 154H0Z" />
      <path fill="#674ab9" d="M0 108C185 69 300 135 354 154H0Z" />
      {Array.from({ length: 29 }, (_, i) => (
        <use
          key={i}
          href="#pine"
          fill="#674ab9"
          transform={`translate(${94 + i * 8} ${80 + i * 1.75 - (i % 4) * 6}) scale(${0.6 + (i % 4) * 0.17})`}
        />
      ))}
      <path fill="#463584" d="M513 154C597 139 665 122 720 105V154Z" />
      {[
        [536, 127, 0.7],
        [574, 118, 0.7],
        [602, 104, 1.1],
        [625, 113, 0.8],
        [645, 77, 1.8],
        [662, 94, 1.4],
        [686, 53, 2.4],
        [710, 27, 3.2],
        [587, 106, 1.1],
        [676, 88, 1.6],
      ].map(([x, y, s]) => (
        <use key={x} href="#pine" fill="#463584" transform={`translate(${x} ${y}) scale(${s})`} />
      ))}
      <path fill="url(#fade)" d="M0 0H720V154H0Z" />
      <g fill="none" stroke="#6c45bf" strokeWidth="1.4" strokeLinecap="round">
        <path d="M175 81C253 104 349 40 300 32C262 28 290 92 390 43" strokeDasharray="4 5" />
        <path d="M530 32q4-2 7 2 1-5 6-5m-29 14q4-1 6 2 1-4 5-4m33 2q3 0 4 2 2-3 4-3" />
      </g>
      <g transform="translate(385 28) rotate(-13)">
        <path fill="#7733e5" d="M0 8L58 0 32 37 19 19Z" />
        <path fill="#c3aaff" d="M17 18L58 0 25 23 17 33Z" />
        <path fill="#5126a2" d="M17 33L25 23 29 27Z" />
        <path fill="#985aff" d="M0 8L58 0 17 18Z" />
      </g>
    </svg>
  )
}
