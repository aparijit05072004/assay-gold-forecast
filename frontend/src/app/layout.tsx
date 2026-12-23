import type { Metadata, Viewport } from "next";
import "@fontsource-variable/bodoni-moda";
import "@fontsource-variable/hanken-grotesk";
import "@fontsource-variable/newsreader";
import "@fontsource/ibm-plex-sans/400.css";
import "@fontsource/ibm-plex-sans/500.css";
import "@fontsource/ibm-plex-sans/600.css";
import "@fontsource-variable/sora";
import "./globals.css";
import Providers from "@/components/Providers";
import Shell from "@/components/Shell";
import { STORAGE_KEY } from "@/lib/themes";

export const metadata: Metadata = {
  title: { default: "Assay — Gold price forecasts", template: "%s · Assay" },
  description:
    "Live XAU/USD and INR gold rates, 1-day to 30-day probabilistic forecasts with confidence bands, the drivers behind them, and a public track record.",
};

export const viewport: Viewport = { themeColor: "#17120c", width: "device-width", initialScale: 1 };

// Applies the saved theme before first paint so there is no flash of the default theme.
const boot = `(function(){try{var c=localStorage.getItem(${JSON.stringify(STORAGE_KEY + ".vars")});if(!c)return;var t=JSON.parse(c),r=document.documentElement;for(var k in t.vars)r.style.setProperty(k,t.vars[k]);r.dataset.mode=t.mode;r.dataset.motion=t.motion;}catch(e){}})();`;

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: boot }} />
      </head>
      <body>
        <Providers>
          <Shell>{children}</Shell>
        </Providers>
      </body>
    </html>
  );
}
