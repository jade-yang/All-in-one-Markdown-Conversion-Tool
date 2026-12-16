export const BRAND_LOGO_SRC = '/logo.webp';

interface BrandLogoProps {
  size?: number;
  className?: string;
}

export function BrandLogo({ size = 32, className = '' }: BrandLogoProps) {
  return (
    <img
      src={BRAND_LOGO_SRC}
      alt="MarkItDown"
      width={size}
      height={size}
      draggable={false}
      className={`shrink-0 select-none object-contain ${className}`}
    />
  );
}
