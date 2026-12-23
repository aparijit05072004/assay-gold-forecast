import Link from "next/link";

export default function NotFound() {
  return (
    <div className="mx-auto max-w-[560px] py-16 text-center">
      <div className="hallmark mx-auto">404</div>
      <h1 className="h-page mt-6">This page failed assay</h1>
      <p className="lede mx-auto mt-3">The address doesn&apos;t match any page. Check the link, or head back to the live dashboard.</p>
      <Link href="/" className="btn btn-primary mt-6">Go to dashboard</Link>
    </div>
  );
}
