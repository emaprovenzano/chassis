import { useEffect, useState } from "react";
import { Outlet } from "react-router";
import { fetchAppSettings } from "@/services/ProjectsService";
import { applyAppSettings } from "@/services/AppSettingsService";
import { useConnections } from "@/hooks/useConnections";
import Onboarding from "@/components/onboarding/Onboarding";

/** The shell (tabs) on the top page, one project in each frame; the first run shows the onboarding over it. */
export default function ShellRoot() {
  const [onboarding, setOnboarding] = useState(false);
  const { connections, refresh } = useConnections();
  useEffect(() => {
    fetchAppSettings().then(
      (data) => {
        applyAppSettings(data);
        // `onboarded` is absent from an older server: then there is no first run to show.
        setOnboarding(data.onboarded === false);
      },
      () => undefined
    );
  }, []);
  return (
    <>
      <Outlet />
      {onboarding && (
        <Onboarding
          connections={connections}
          onRefreshConnections={refresh}
          onFinished={() => setOnboarding(false)}
          onProjectAdded={() => undefined}
        />
      )}
    </>
  );
}
