import { Component } from "react";

/** Top-level crash guard - without this, any unhandled render error (a bad API shape, a
 * null a component didn't expect) takes down the whole app to a blank white screen with
 * no way back short of knowing to hit reload. Catches render-phase errors in anything
 * below it; it can't catch errors in event handlers or async code (those are handled
 * individually where they happen, e.g. TanStack Query's onError). */
export class ErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false };
  }

  static getDerivedStateFromError() {
    return { hasError: true };
  }

  componentDidCatch(error, info) {
    console.error("Unhandled error in render tree:", error, info);
  }

  render() {
    if (!this.state.hasError) return this.props.children;
    return (
      <div className="center-page">
        <div className="auth-card">
          <h1>Something went wrong</h1>
          <p>
            This page hit an unexpected error. Your data is safe - try reloading. If it keeps
            happening, let the Ordering Data Management admin know what you were doing when it
            happened.
          </p>
          <button type="button" className="btn btn-primary" onClick={() => window.location.reload()}>
            Reload
          </button>
        </div>
      </div>
    );
  }
}
