import "./BrandMark.scss";

/** The chassis symbol (docs/brand/icon-symbol.svg) in the theme colours. */
export default function BrandMark() {
  return (
    <svg className="ic brand-mark" viewBox="0 0 24 24" aria-hidden="true">
      <path
        className="brand-mark__outer"
        d="M18.97 4.83A10 10 0 1 0 18.97 19.17"
      />
      <path
        className="brand-mark__middle"
        d="M16.62 7.25A6.625 6.625 0 1 0 16.62 16.75"
      />
      <path
        className="brand-mark__inner"
        d="M14.26 9.67A3.25 3.25 0 1 0 14.26 14.33"
      />
    </svg>
  );
}
