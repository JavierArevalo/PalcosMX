/**
 * Palcos OwnerCTA — Cinematic Dark Luxury
 * Section for venue owners to list their spaces
 * Dark background with gold accents, split layout
 */
import { motion } from "framer-motion";
import { TrendingUp, Shield, Clock, ChevronRight } from "lucide-react";
import { useLocation } from "wouter";
import { HashLink } from "@/components/HashLink";
import { useAuth } from "@/contexts/AuthContext";

const OWNER_IMG = "/images/owner.webp";

const benefits = [
  {
    icon: TrendingUp,
    title: "Maximiza tus Ingresos",
    description: "Renta tu palco en las fechas que no vas a usar. Tú eliges los eventos y el precio.",
  },
  {
    icon: Shield,
    title: "Tú Decides a Quién Rentar",
    description: "Revisa el perfil de cada solicitante antes de aceptar. Los pagos se procesan en línea con tarjeta.",
  },
  {
    icon: Clock,
    title: "Gestión Sin Esfuerzo",
    description: "Registra tu palco y, una vez aprobado tu perfil, publica tus fechas y recibe solicitudes en un solo lugar.",
  },
];

export default function OwnerCTA() {
  const { user } = useAuth();
  const [, navigate] = useLocation();

  // Owners land on their dashboard; everyone else starts owner onboarding
  // at /publicar (guests sign up first and are brought back there).
  const handlePublish = () => navigate(user?.owner ? "/mis-palcos" : "/publicar");

  return (
    <section id="owners" className="relative py-24 lg:py-32 overflow-hidden bg-[oklch(0.09_0.005_260)]">
      {/* Background gradient accent */}
      <div className="absolute top-0 right-0 w-1/2 h-full opacity-10 pointer-events-none"
        style={{ background: "radial-gradient(ellipse at 80% 50%, oklch(0.72 0.12 75), transparent 70%)" }}
      />

      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-12 lg:gap-16 items-center">

          {/* Left: Image */}
          <motion.div
            initial={{ opacity: 0, x: -40 }}
            whileInView={{ opacity: 1, x: 0 }}
            viewport={{ once: true, margin: "-80px" }}
            transition={{ duration: 0.8 }}
            className="relative order-2 lg:order-1"
          >
            <div className="relative rounded-lg overflow-hidden aspect-[4/3]">
              <img
                src={OWNER_IMG}
                alt="Propietario de palco"
                className="w-full h-full object-cover"
              />
              <div className="absolute inset-0 bg-gradient-to-tr from-[oklch(0.09_0.005_260/60%)] via-transparent to-transparent" />
            </div>

          </motion.div>

          {/* Right: Content */}
          <motion.div
            initial={{ opacity: 0, x: 40 }}
            whileInView={{ opacity: 1, x: 0 }}
            viewport={{ once: true, margin: "-80px" }}
            transition={{ duration: 0.8 }}
            className="order-1 lg:order-2"
          >
            <div className="flex items-center gap-4 mb-4">
              <div className="gold-divider" />
              <span className="text-xs tracking-widest uppercase text-[oklch(0.72_0.12_75)] font-medium" style={{ fontFamily: "'Outfit', sans-serif" }}>
                Para Propietarios
              </span>
            </div>

            <h2
              className="text-4xl sm:text-5xl lg:text-6xl font-bold text-white mb-4 leading-tight"
              style={{ fontFamily: "'Cormorant Garamond', serif" }}
            >
              ¿Tienes un Palco?
              <br />
              <span className="text-gold-gradient italic">Publícalo.</span>
            </h2>

            <p
              className="text-[oklch(0.65_0.010_260)] mb-10 leading-relaxed text-base"
              style={{ fontFamily: "'Outfit', sans-serif", fontWeight: 300 }}
            >
              Conectamos tu palco con personas que buscan vivir cada evento con una experiencia premium.
            </p>

            {/* Benefits */}
            <div className="space-y-6 mb-10">
              {benefits.map((benefit, i) => (
                <motion.div
                  key={i}
                  initial={{ opacity: 0, x: 20 }}
                  whileInView={{ opacity: 1, x: 0 }}
                  viewport={{ once: true }}
                  transition={{ duration: 0.5, delay: 0.1 * i }}
                  className="flex gap-4"
                >
                  <div className="w-10 h-10 rounded-md bg-[oklch(0.72_0.12_75/12%)] border border-[oklch(0.72_0.12_75/20%)] flex items-center justify-center shrink-0 mt-0.5">
                    <benefit.icon size={16} className="text-[oklch(0.72_0.12_75)]" />
                  </div>
                  <div>
                    <h4
                      className="text-base font-semibold text-white mb-1"
                      style={{ fontFamily: "'Cormorant Garamond', serif" }}
                    >
                      {benefit.title}
                    </h4>
                    <p
                      className="text-sm text-[oklch(0.58_0.010_260)] leading-relaxed"
                      style={{ fontFamily: "'Outfit', sans-serif", fontWeight: 300 }}
                    >
                      {benefit.description}
                    </p>
                  </div>
                </motion.div>
              ))}
            </div>

            {/* CTA Buttons */}
            <div className="flex flex-col sm:flex-row gap-3">
              <button
                onClick={handlePublish}
                className="btn-gold px-8 py-4 rounded-sm text-sm flex items-center justify-center gap-2 group"
              >
                Publicar Mi Palco
                <ChevronRight size={16} className="group-hover:translate-x-1 transition-transform" />
              </button>
              <HashLink
                href="/#how-it-works"
                className="px-8 py-4 rounded-sm text-sm font-medium border border-white/15 text-[oklch(0.75_0.008_80)] hover:border-[oklch(0.72_0.12_75/40%)] hover:text-white transition-all duration-300 text-center cursor-pointer"
                style={{ fontFamily: "'Outfit', sans-serif" }}
              >
                Saber Más
              </HashLink>
            </div>
          </motion.div>
        </div>
      </div>
    </section>
  );
}
