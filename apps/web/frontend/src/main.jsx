import React from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Route, Routes } from "react-router-dom";

import Layout from "./Layout.jsx";
import Home from "./pages/Home.jsx";
import Certificates from "./pages/Certificates.jsx";
import MetricsDoctor from "./pages/MetricsDoctor.jsx";
import Settings from "./pages/Settings.jsx";
import Scenarios from "./pages/Scenarios.jsx";
import ScrapeCheck from "./pages/ScrapeCheck.jsx";
import Chaos from "./pages/Chaos.jsx";
import ProjectStatus from "./pages/ProjectStatus.jsx";
import "./styles.css";

createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <BrowserRouter>
      <Routes>
        <Route element={<Layout />}>
          <Route index element={<Home />} />
          <Route path="moduly/certifikaty" element={<Certificates />} />
          <Route path="moduly/sber-metrik" element={<ScrapeCheck />} />
          <Route path="moduly/diagnostika-metrik" element={<MetricsDoctor />} />
          <Route path="moduly/rizena-porucha" element={<Chaos />} />
          <Route path="scenare" element={<Scenarios />} />
          <Route path="nastaveni" element={<Settings />} />
          <Route path="stav" element={<ProjectStatus />} />
          <Route path="*" element={<Home />} />
        </Route>
      </Routes>
    </BrowserRouter>
  </React.StrictMode>,
);
