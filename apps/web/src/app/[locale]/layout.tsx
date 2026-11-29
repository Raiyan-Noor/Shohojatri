import type { Metadata, Viewport } from "next";
import { Baloo_Da_2, Hind_Siliguri } from "next/font/google";
import localFont from "next/font/local";
import { notFound } from "next/navigation";
import { hasLocale, NextIntlClientProvider } from "next-intl";
import { getTranslations, setRequestLocale } from "next-intl/server";

import { DemoBanner } from "@/components/app/demo-banner";
import { Providers } from "@/components/providers";
import { routing } from "@/lib/i18n/routing";

import "../globals.css";

// Self-hosted by next/font at build time. Variables are consumed by --font-body / --font-display
// in src/styles/tokens.css.
const hind = Hind_Siliguri({
  subsets: ["bengali", "latin"],
  weight: ["400", "500", "600", "700"],
  variable: "--font-hind",
  display: "swap",
});
const baloo = Baloo_Da_2({
  subsets: ["bengali", "latin"],
  weight: ["500", "600", "700", "800"],
  variable: "--font-baloo",
  display: "swap",
});

// Bengali digits only (U+09E6–09EF). Hind Siliguri draws ১ as a closed loop, which reads as
// wrong to Bangla speakers used to the open curve every other Bengali face uses. This is a
// 3.8 KB subset of Noto Sans Bengali (variable, wght 100–900) listed ahead of Hind Siliguri in
// --font-body/--font-display; unicode-range keeps it from touching letters or Latin digits.
// next/font/google can't set unicode-range, which is why this is a local font.
const bnDigits = localFont({
  src: "../fonts/NotoSansBengali-digits.woff2",
  weight: "100 900",
  variable: "--font-bn-digits",
  display: "swap",
  declarations: [{ prop: "unicode-range", value: "U+09E6-09EF" }],
});

export function generateStaticParams() {
  return routing.locales.map((locale) => ({ locale }));
}

export async function generateMetadata({ params }: LayoutProps<"/[locale]">): Promise<Metadata> {
  const { locale } = await params;
  if (!hasLocale(routing.locales, locale)) return {};
  const t = await getTranslations({ locale, namespace: "meta" });
  return {
    title: { default: t("title"), template: `%s · ${t("title")}` },
    description: t("description"),
    // A pitch demo: kept out of search engines (next.config.ts also sends X-Robots-Tag).
    robots: { index: false, follow: false },
    icons: { apple: "/icons/apple-touch-icon.png" },
    appleWebApp: { capable: true, title: t("title"), statusBarStyle: "default" },
    // Next only emits the standard mobile-web-app-capable tag; older iOS needs Apple's name.
    other: { "apple-mobile-web-app-capable": "yes" },
  };
}

export const viewport: Viewport = { themeColor: "#004E8B" };

export default async function LocaleLayout({ children, params }: LayoutProps<"/[locale]">) {
  const { locale } = await params;
  if (!hasLocale(routing.locales, locale)) notFound();
  setRequestLocale(locale);

  return (
    <html lang={locale} className={`${hind.variable} ${baloo.variable} ${bnDigits.variable}`}>
      <body className="min-h-dvh">
        <NextIntlClientProvider>
          <Providers>
            <DemoBanner />
            {children}
          </Providers>
        </NextIntlClientProvider>
      </body>
    </html>
  );
}
