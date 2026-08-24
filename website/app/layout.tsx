import type { Metadata, Viewport } from "next";
import "./globals.css";

export const metadata: Metadata = {
  metadataBase: new URL("https://fs-diloco-docs.unbearablefate.chatgpt.site"),
  title: {
    default: "FS-DiLoCo Documentation",
    template: "%s · FS-DiLoCo",
  },
  description:
    "面向 Miyabi 共享文件系统的 Decoupled DiLoCo 原型文档：训练流程、容错机制、操作方法、架构与源码参考。",
  applicationName: "FS-DiLoCo Documentation",
  keywords: [
    "Decoupled DiLoCo",
    "distributed training",
    "shared filesystem",
    "Miyabi",
    "PBS",
  ],
  openGraph: {
    type: "website",
    title: "FS-DiLoCo Documentation",
    description:
      "Filesystem-based Decoupled DiLoCo training flows, fault tolerance, operations, architecture, and source reference.",
    images: [{ url: "/og.png", width: 1731, height: 909 }],
  },
  twitter: {
    card: "summary_large_image",
    title: "FS-DiLoCo Documentation",
    description:
      "Filesystem-based Decoupled DiLoCo training flows, fault tolerance, operations, architecture, and source reference.",
    images: ["/og.png"],
  },
};

export const viewport: Viewport = {
  colorScheme: "dark",
  themeColor: "#07110f",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="zh-CN">
      <body>{children}</body>
    </html>
  );
}
