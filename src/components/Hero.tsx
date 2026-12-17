import { APP_NAME, APP_TAGLINE } from "../lib/constants";
import { LogoMark } from "./LogoMark";

export function Hero() {
  return (
    <section className="flex flex-col items-center justify-center text-center">
      <LogoMark decorative className="h-[72px] w-[72px] rounded-[18px]" />
      <h1 className="mt-4 text-[30px] font-bold leading-[1.15] tracking-[-0.03em] text-ink">
        Welcome to {APP_NAME}
      </h1>
      <p className="mt-1.5 text-[15px] font-medium leading-snug tracking-[-0.01em] text-ink-muted">
        {APP_TAGLINE}
      </p>
    </section>
  );
}
