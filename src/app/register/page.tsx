import { Footer } from "@/components/Footer";
import { MeshBackground } from "@/components/MeshBackground";
import { Navbar } from "@/components/Navbar";
import { RegisterView } from "@/components/RegisterView";

export default function RegisterPage() {
  return (
    <div id="top" className="relative flex min-h-screen flex-col">
      <MeshBackground />
      <Navbar />
      <RegisterView showBackLink />
      <Footer />
    </div>
  );
}
