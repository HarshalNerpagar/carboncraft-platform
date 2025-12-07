"use client";

import {
  createContext,
  useState,
  useContext,
  type ReactNode,
  type Dispatch,
  type SetStateAction,
} from "react";

// Type definitions
interface ExpandedContextType {
  expanded: boolean;
  setExpanded: Dispatch<SetStateAction<boolean>>;
}

// Create Context with default values
const ExpandedContext = createContext<ExpandedContextType | undefined>(
  undefined
);

// Provider Props
interface ExpandedProviderProps {
  children: ReactNode;
}

/**
 * ExpandedProvider Component
 * Manages the expanded/collapsed state for mobile menu and other UI elements
 */
export function ExpandedProvider({ children }: ExpandedProviderProps) {
  const [expanded, setExpanded] = useState(false);

  return (
    <ExpandedContext.Provider value={{ expanded, setExpanded }}>
      {children}
    </ExpandedContext.Provider>
  );
}

/**
 * Custom hook to use the Expanded context
 * @throws Error if used outside of ExpandedProvider
 */
export function useExpanded(): ExpandedContextType {
  const context = useContext(ExpandedContext);

  if (context === undefined) {
    throw new Error("useExpanded must be used within an ExpandedProvider");
  }

  return context;
}

export default ExpandedContext;
