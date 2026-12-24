import type { Metadata } from "next";

import "./globals.css";

export const metadata: Metadata = {
  title: "Logistics Intelligence",
  description: "Shipment operations platform",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className="h-full antialiased">
      <body className="min-h-full">{children}</body>
    </html>
  );
}
