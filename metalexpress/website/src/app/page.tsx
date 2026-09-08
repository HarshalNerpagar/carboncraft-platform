import Nav from "@/components/Nav";
import StickyBar from "@/components/StickyBar";
import ProductGallery from "@/components/ProductGallery";
import ProductInfo from "@/components/ProductInfo";
import Configurator from "@/components/Configurator";
import Engraving from "@/components/Engraving";
import Process from "@/components/Process";
import VideoShowcase from "@/components/VideoShowcase";
// import SocialProof from "@/components/SocialProof"; // hidden per request (cards gallery)
import Testimonials from "@/components/Testimonials";
import FAQ from "@/components/FAQ";
import Newsletter from "@/components/Newsletter";
import Footer from "@/components/Footer";

export default function Home() {
  return (
    <>
      <div id="top" />
      <Nav />

      <main className="overflow-x-hidden pb-24 sm:pb-0">
        {/* PRODUCT / BUY BOX */}
        <section
          id="product"
          className="mx-auto max-w-shell px-5 pb-10 pt-6 sm:px-8 sm:pt-10 lg:pb-20"
        >
          <p className="eyebrow mb-5 text-center lg:text-left">
            American Express · Metal Conversion
          </p>
          <div className="grid gap-8 lg:grid-cols-2 lg:gap-16">
            <div className="min-w-0">
              <ProductGallery />
            </div>
            <div className="min-w-0 lg:pt-2">
              <ProductInfo />
              <Configurator />
            </div>
          </div>
        </section>

        <VideoShowcase />
        <Engraving />
        <Process />
        {/* <SocialProof /> — hidden per request ("Over 2,000 cards reborn in metal" gallery) */}
        <Testimonials />
        <FAQ />
        <Newsletter />
      </main>

      <Footer />

      <StickyBar />
    </>
  );
}
