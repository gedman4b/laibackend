import "./globals.css";

export const metadata = {
  title: "SEC Filing Intelligence",
  description: "Grounded financial answers from SEC filings.",
};

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
