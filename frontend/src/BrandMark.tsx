interface BrandMarkProps {
  size?: number;
  className?: string;
}

export function BrandMark({ size = 40, className }: BrandMarkProps) {
  return (
    <svg
      aria-hidden="true"
      className={className ? `brand-mark ${className}` : 'brand-mark'}
      width={size}
      height={size}
      viewBox="0 0 48 48"
      fill="none"
    >
      <rect className="brand-mark__bg" x="1" y="1" width="46" height="46" rx="14" />
      <path
        className="brand-mark__stroke"
        d="M24 6.8L37.2 11.9V23.2C37.2 31.7 31.4 37.7 24 41.2C16.6 37.7 10.8 31.7 10.8 23.2V11.9Z"
        strokeWidth="2.8"
        strokeLinejoin="round"
      />
      <path
        className="brand-mark__solid"
        d="M26.8 14.5L18.6 25.4H23.6L21 33.6L29.2 22.6H24.2Z"
      />
      <circle className="brand-mark__dot" cx="36.6" cy="11.6" r="3.1" />
    </svg>
  );
}
