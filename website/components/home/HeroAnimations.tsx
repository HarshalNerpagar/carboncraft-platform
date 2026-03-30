/**
 * HeroAnimations - Server component with CSS animation
 * Replaces framer-motion opacity fade-in with pure CSS for zero JS cost.
 */
export default function HeroAnimations() {
  return (
    <div className="text-center md:text-left animate-fade-in-delayed">
      <p className="text-yellow-400 font-ui font-bold text-sm tracking-wide">
        SAVE Rs. 12,000 TODAY{" "}
        <span className="line-through text-gray-400 font-normal">
          Rs. 14,999
        </span>
      </p>
    </div>
  );
}
