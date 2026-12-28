import type { Metadata } from "next";
import Link from "next/link";
import { ArrowLeft } from "lucide-react";

export const metadata: Metadata = {
  title: "Politique de confidentialité",
  description:
    "Détails sur les données traitées par Kora V3, la conservation des exports et vos droits.",
};

export default function PrivacyPage() {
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
          <h1>Politique de confidentialité</h1>
          <p className="legal-updated">Dernière mise à jour : décembre 2026</p>

          <section>
            <h2>1. Données traitées</h2>
            <p>
              Kora V3 traite deux catégories d&apos;informations : les comptes des équipes
              marketing autorisées (nom, adresse e-mail, rôle, mot de passe chiffré) et les
              données joueurs fournies par chaque plateforme partenaire en lecture seule.
              Aucune donnée bancaire sensible n&apos;est enregistrée par l&apos;outil.
            </p>
          </section>

          <section>
            <h2>2. Cloisonnement et Jeu Responsable</h2>
            <p>
              Chaque plateforme possède son propre espace isolé en base de données. Un compte
              assigné à une marque ne peut jamais lire les données d&apos;une autre marque.
              Les joueurs signalés au titre du Jeu Responsable sont exclus automatiquement
              de chaque export de campagne et de chaque liste Excel.
            </p>
          </section>

          <section>
            <h2>3. Conservation des fichiers</h2>
            <p>
              Les fichiers générés lors des campagnes (affiches PNG et listes Excel) sont
              conservés pendant 30 jours au maximum puis supprimés automatiquement. Kora ne
              revend et ne partage jamais les données avec des régies publicitaires.
            </p>
          </section>

          <section>
            <h2>4. Cookies et mesure d&apos;audience</h2>
            <p>
              Un cookie de session sécurisé (HttpOnly) est indispensable pour garder votre
              connexion active. Si une mesure d&apos;audience anonyme (Plausible Analytics)
              est activée en production, elle n&apos;est chargée qu&apos;après votre accord
              dans le bandeau affiché lors de votre première visite.
            </p>
          </section>

          <section>
            <h2>5. Vos droits</h2>
            <p>
              Pour demander l&apos;accès, la rectification ou la suppression d&apos;un
              compte utilisateur, contactez l&apos;administrateur de votre groupe à
              l&apos;adresse admin@kora.com.
            </p>
          </section>
        </article>
      </div>
    </main>
  );
}
