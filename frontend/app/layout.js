import "./globals.css";

export const metadata = {
  title: "Olist Support - PFA EMSI 43",
  description: "Multi-agent customer support demo (LangGraph + FastAPI + local LLM)",
};

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
