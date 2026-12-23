import "./globals.css";

export const metadata = {
  title: "Support Center",
  description: "Customer support for your orders: tracking, problems and refunds.",
};

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
