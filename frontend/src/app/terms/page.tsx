import type { Metadata } from "next";
import Link from "next/link";
import { ArrowLeft } from "lucide-react";

export const metadata: Metadata = {
  title: "Conditions générales",
  description:
    "Règles d'utilisation de l'espace marketing Kora V3 pour les équipes autorisées.",
};

export default function TermsPage() {
  return (
    <main className="legal-page">
      <div className="legal-container">
        <header className="legal-header">
          <div className="kora-logo-wrap md">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img className="kora-logo-img logo-for-light" src="/kora_logo_light_bg.png" alt="Kora" />
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img className="kora-logo-img logo-for-dark" src="/kora_logo_dark_bg.png" alt="Kora" />
          </div>
          <Link href="/" className="btn-outline sm">
            <ArrowLeft size={14} />
            <span>Retour à Kora</span>
          </Link>
        </header>

        <article className="legal-card">
          <h1>Conditions générales d&apos;utilisation</h1>
          <p className="legal-updated">Dernière mise à jour : décembre 2026</p>

          <section>
            <h2>1. Objet de l&apos;outil</h2>
            <p>
              Kora V3 assiste les équipes marketing des plateformes de paris sportifs dans
              l&apos;analyse de leurs joueurs et la préparation de campagnes. L&apos;outil
              n&apos;envoie jamais de SMS directement aux parieurs : chaque responsable
              marketing valide et déclenche ses envois avec ses propres prestataires.
            </p>
          </section>

          <section>
            <h2>2. Accès et confidentialité des comptes</h2>
            <p>
              L&apos;accès est strictement nominatif et attribué par l&apos;administrateur
              du groupe. Chaque utilisateur s&apos;engage à protéger son mot de passe et à
              ne pas partager ses identifiants avec des tiers.
            </p>
          </section>

          <section>
            <h2>3. Respect du Jeu Responsable</h2>
            <p>
              Les équipes utilisatrices doivent respecter la réglementation locale sur les
              jeux d&apos;argent et la mention 18+. Les joueurs protégés ou auto-exclus
              doivent rester écartés de toute relance commerciale.
            </p>
          </section>

          <section>
            <h2>4. Exactitude des contenus générés</h2>
            <p>
              Les cotes sportives et les prédictions de risque proviennent des sources
              configurées par la plateforme. Avant de diffuser une affiche ou un SMS, le
              marketeur reste responsable de la relecture finale des offres commerciales et
              des horaires affichés.
            </p>
          </section>

          <section>
            <h2>5. Disponibilité</h2>
            <p>
              Le service peut être suspendu brièvement pour maintenance ou mise à jour de
              sécurité. Pour toute question opérationnelle, contactez admin@kora.com.
            </p>
          </section>
        </article>
      </div>
    </main>
  );
}
