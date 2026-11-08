import { useState } from "react";
import { PixelLogo } from "../components/PixelLogo";
import "./TitlePage.css";

/** The time-lapse to play in the top half: put the file at UI/public/abudhabi-timelapse.mp4 (any licensed Abu Dhabi
 *  time-lapse). Until it is there, or if it cannot play, a drawn day-to-night sky over a skyline stands in. */
const VIDEO = "/abudhabi-timelapse.mp4";

/** The title page: a time-lapse of Abu Dhabi on the top half, the name in bold underneath and one button into the
 *  prototype. The app loads behind it, so the Simulator is ready the moment the button is pressed. */
export function TitlePage({ onExplore }: { onExplore: () => void }) {
  const [videoOk, setVideoOk] = useState(true);
  return (
    <div className="title-page">
      <div className="title-media">
        <div className="title-fallback" aria-hidden="true">
          <div className="sky" />
          <div className="sun" />
          <svg className="skyline" viewBox="0 0 1200 260" preserveAspectRatio="xMidYMax slice">
            <path d="M0 260 V200 H60 V170 H90 V200 H130 V120 H160 V95 H175 V120 H205 V200 H240 V150 H275 V200 H300 V60 Q318 20 336 60 V200 H370 V140 H410 V110 H440 V200
                     H480 V170 H520 V80 H540 V40 H555 V80 H575 V200 H610 V130 H650 V200 H690 V100 Q715 70 740 100 V200 H780 V160 H820 V200 H850 V70 H880 V200
                     H910 V140 H950 V115 H980 V200 H1020 V90 H1045 V55 H1060 V90 H1085 V200 H1120 V160 H1160 V200 H1200 V260 Z" />
            <rect className="water" x="0" y="236" width="1200" height="24" />
          </svg>
          <div className="lights" />
        </div>
        {videoOk && <video className="title-video" src={VIDEO} autoPlay muted loop playsInline onError={() => setVideoOk(false)} />}
      </div>
      <div className="title-text">
        <h1 className="title-logo"><PixelLogo /></h1>
        <button className="btn btn-primary title-button" onClick={onExplore}>Explore the prototype</button>
      </div>
    </div>
  );
}
