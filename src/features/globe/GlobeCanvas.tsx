import { useEffect, useRef } from "react";
import {
  Cartesian3,
  Color,
  Credit,
  UrlTemplateImageryProvider,
  Viewer,
} from "cesium";

interface Props {
  onViewerReady: (viewer: Viewer) => void;
}

export function GlobeCanvas({ onViewerReady }: Props) {
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!containerRef.current) return;

    let viewer: Viewer | undefined;
    let cancelled = false;
    let rotationFrame: number | undefined;

    const createViewer = () => {
      const imageryProvider = new UrlTemplateImageryProvider({
        url: "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        credit: new Credit(
          "Tiles © Esri — Source: Esri, Maxar, Earthstar Geographics, and the GIS User Community",
        ),
        maximumLevel: 19,
      });

      viewer = new Viewer(containerRef.current!, {
        animation: false,
        baseLayerPicker: false,
        fullscreenButton: false,
        geocoder: false,
        homeButton: false,
        infoBox: false,
        sceneModePicker: false,
        selectionIndicator: false,
        timeline: false,
        navigationHelpButton: false,
        shouldAnimate: true,
        // Disable Cesium's default basemap, then add our imagery explicitly below.
        baseLayer: false,
        contextOptions: {
          webgl: { alpha: true, antialias: true },
        },
      });

      if (cancelled) {
        viewer.destroy();
        return;
      }

      // Explicitly attach the imagery layer. This avoids relying on the deprecated
      // Viewer.imageryProvider initialization path and ensures both scene modes use it.
      const imageryLayer = viewer.imageryLayers.addImageryProvider(imageryProvider);
      imageryLayer.alpha = 1;
      imageryLayer.brightness = 1.0;
      imageryLayer.contrast = 1.0;
      imageryLayer.saturation = 1.0;

      const scene = viewer.scene;
      scene.backgroundColor = Color.fromCssColorString("#050b13");
      scene.globe.show = true;
      scene.globe.baseColor = Color.fromCssColorString("#10283a");
      scene.globe.enableLighting = true;
      scene.globe.showGroundAtmosphere = true;
      scene.globe.atmosphereLightIntensity = 8.0;
      scene.fog.enabled = true;
      scene.fog.density = 0.00012;

      scene.screenSpaceCameraController.minimumZoomDistance = 1_000_000;
      scene.screenSpaceCameraController.maximumZoomDistance = 30_000_000;

      viewer.camera.setView({
        destination: new Cartesian3(
          13_378_137.0,
          -4_650_000.0,
          4_140_000.0,
        ),
      });

      // Keep a gentle orbital drift without forcing a React render every frame.
      const rotate = () => {
        if (!viewer || viewer.isDestroyed() || cancelled) return;
        if (scene.mode === 3 && !scene.screenSpaceCameraController.enableInputs) {
          rotationFrame = window.requestAnimationFrame(rotate);
          return;
        }
        if (scene.mode === 3 && !viewer.isDestroyed()) {
          viewer.camera.rotate(Cartesian3.UNIT_Z, 0.000018);
        }
        rotationFrame = window.requestAnimationFrame(rotate);
      };
      rotationFrame = window.requestAnimationFrame(rotate);

      imageryProvider.errorEvent.addEventListener((error) => {
        console.error("AI Captain satellite imagery tile error:", error);
      });

      onViewerReady(viewer);
    };

    createViewer();

    return () => {
      cancelled = true;
      if (rotationFrame !== undefined) window.cancelAnimationFrame(rotationFrame);
      if (viewer && !viewer.isDestroyed()) viewer.destroy();
    };
  }, [onViewerReady]);

  return (
    <div
      className="cesium-container"
      ref={containerRef}
      aria-label="Interactive Earth and world map"
    />
  );
}