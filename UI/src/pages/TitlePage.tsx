import { useEffect, useState } from "react";
import "./TitlePage.css";

/** The Abu Dhabi time-lapse behind the page: put the file at UI/public/abudhabi-timelapse.mp4 (any licensed
 *  clip; 1080p or 4K, a few MB). Until it is there, or if it cannot play, the poster's colour blocks stand in. */
const VIDEO = "/abudhabi-timelapse.mp4";

/** The title page, one still screen in the poster's style: the time-lapse (or the poster's colour blocks) under a violet
 *  wash, the stripes, the university, the name, the team, the headline and one button. Nothing scrolls or moves under the
 *  hand. The app loads behind it, so the Simulator is ready at once. */
export function TitlePage({ onExplore }: { onExplore: () => void }) {
  const [videoOk, setVideoOk] = useState(true);
  useEffect(() => {
    document.documentElement.classList.add("title-lock");
    return () => document.documentElement.classList.remove("title-lock");
  }, []);

  return (
    <div className="title-page">
      <div className="title-bg" aria-hidden="true">
        <div className="title-shapes"><i className="shape s-blue" /><i className="shape s-mint" /><i className="shape s-cyan" /></div>
        {videoOk && <video className="title-video" src={VIDEO} autoPlay muted loop playsInline onError={() => setVideoOk(false)} />}
        <div className="title-wash" />
        <span className="title-stripes"><i /><i /><i /></span>
      </div>

      <div className="title-hero">
        <p className="title-kicker rise" style={{ ["--d" as string]: "0.05s" }}>Mohamed bin Zayed University of Artificial Intelligence</p>
        <p className="title-brand rise" style={{ ["--d" as string]: "0.15s" }}>MBZUAI Analytics</p>
        <div className="title-team rise" style={{ ["--d" as string]: "0.25s" }}>
          <span className="title-names left"><span>Adam Badr</span><span>Diana Andreea Vasile</span></span>
          <span className="title-rule" />
          <span className="title-names right"><span>Islam Aldaraghmeh</span><span>Lamya Rashed Ali Gharib Juma</span></span>
        </div>
        <h1 className="title-headline">
          <span className="title-lead rise" style={{ ["--d" as string]: "0.35s" }}>We present to you</span>
          <span className="rise" style={{ ["--d" as string]: "0.5s" }}>a reliable, robust system.</span>
        </h1>
        <button className="title-cta rise" style={{ ["--d" as string]: "0.65s" }} onClick={onExplore}>Explore the prototype <span aria-hidden="true">→</span></button>
      </div>
    </div>
  );
}
