import { useState } from "react";
import "./TitlePage.css";

/** The time-lapse to play in the top half: put the file at UI/public/abudhabi-timelapse.mp4 (any licensed Abu Dhabi
 *  time-lapse). Until it is there, or if it cannot play, the poster's colour blocks stand in. */
const VIDEO = "/abudhabi-timelapse.mp4";

/** The title page: the top half for the Abu Dhabi time-lapse, then the name, one line on what it does and one button
 *  into the prototype. The app loads behind it, so the Simulator is ready the moment the button is pressed. */
export function TitlePage({ onExplore }: { onExplore: () => void }) {
  const [videoOk, setVideoOk] = useState(true);
  return (
    <div className="title-page">
      <div className="title-media">
        <div className="title-shapes" aria-hidden="true">
          <i className="shape s-blue" /><i className="shape s-mint" /><i className="shape s-cyan" />
          <span className="stripes"><i /><i /><i /></span>
          <span className="lines"><i /><i /><i /></span>
        </div>
        {videoOk && <video className="title-video" src={VIDEO} autoPlay muted loop playsInline onError={() => setVideoOk(false)} />}
      </div>
      <div className="title-text">
        <div className="title-deco" aria-hidden="true">
          <i className="d-circle" /><i className="d-bar" /><i className="d-block" />
          <span className="d-lines"><i /><i /><i /></span>
          <span className="d-steps"><i /><i /><i /></span>
        </div>
        <p className="title-kicker">Mohamed bin Zayed University of Artificial Intelligence</p>
        <h1>MBZUAI Analytics</h1>
        <div className="title-team">
          <span className="title-names left"><span>Adam Badr</span><span>Diana Andreea Vasile</span></span>
          <span className="title-rule" />
          <span className="title-names right"><span>Islam Aldaraghmeh</span><span>Lamya Rashed Ali Gharib Juma</span></span>
        </div>
        <button className="btn btn-primary title-button" onClick={onExplore}>Explore the prototype</button>
      </div>
    </div>
  );
}
