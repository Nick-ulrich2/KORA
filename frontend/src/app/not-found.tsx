import Link from "next/link";
import { ArrowLeft } from "lucide-react";

export default function NotFoundPage() {
  return (
    <main className="not-found-page">
      <div className="not-found-card">
        <div className="kora-logo-wrap md" style={{ marginBottom: 20 }}>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img className="kora-logo-img logo-for-light" src="/kora_logo_light_bg.png" alt="Kora" />
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img className="kora-logo-img logo-for-dark" src="/kora_logo_dark_bg.png" alt="Kora" />
        </div>
        <div className="not-found-code">404</div>
        <h1>Page introuvable</h1>
        <p>
          L&apos;adresse demandée n&apos;existe plus ou a été déplacée. Revenez à
          l&apos;accueil pour reprendre votre session.
        </p>
        <Link href="/" className="btn-primary">
          <ArrowLeft size={15} />
          <span>Retour à Kora</span>
        </Link>
      </div>
    </main>
  );
}
