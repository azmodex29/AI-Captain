import { create } from "zustand";

export type ViewMode = "globe" | "map";
export type TransitionStatus = "idle" | "to-map" | "to-globe";

interface AppState {
  viewMode: ViewMode;
  transitionStatus: TransitionStatus;
  setViewMode: (mode: ViewMode, status: TransitionStatus) => void;
}

export const useAppStore = create<AppState>((set) => ({
  viewMode: "globe",
  transitionStatus: "idle",
  setViewMode: (viewMode, transitionStatus) => set({ viewMode, transitionStatus }),
}));