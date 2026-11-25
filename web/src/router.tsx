import { createBrowserRouter, Navigate } from 'react-router'
import { StaffLayout } from '@/components/StaffLayout'
import { ActivityPage } from '@/pages/ActivityPage'
import { DisplayPage } from '@/pages/DisplayPage'
import { JoinPage } from '@/pages/JoinPage'
import { LoginPage } from '@/pages/LoginPage'
import { MedicinePage } from '@/pages/MedicinePage'
import { MedicinesPage } from '@/pages/MedicinesPage'
import { QueuePage } from '@/pages/QueuePage'
import { SetPage, SetsPage } from '@/pages/SetsPage'
import { SettingsPage } from '@/pages/SettingsPage'
import { TasksPage } from '@/pages/TasksPage'
import { TokenStatusPage } from '@/pages/TokenStatusPage'
import { VisitPage } from '@/pages/VisitPage'

export const router = createBrowserRouter([
  // Public: patients open these from the QR code. No login.
  { path: '/join/:slug', element: <JoinPage /> },
  { path: '/status/:statusKey', element: <TokenStatusPage /> },

  { path: '/login', element: <LoginPage /> },

  // Staff: everything inside needs a nurse or doctor login.
  {
    element: <StaffLayout />,
    children: [
      { path: '/', element: <Navigate to="/queue" replace /> },
      { path: '/queue', element: <QueuePage /> },
      { path: '/visits/:visitId', element: <VisitPage /> },
      { path: '/tasks', element: <TasksPage /> },
      { path: '/medicines', element: <MedicinesPage /> },
      { path: '/medicines/:drugId', element: <MedicinePage /> },
      { path: '/sets', element: <SetsPage /> },
      { path: '/sets/new', element: <SetPage /> },
      { path: '/sets/:setId', element: <SetPage /> },
      { path: '/settings', element: <SettingsPage /> },
      { path: '/activity', element: <ActivityPage /> },
    ],
  },
  { element: <StaffLayout bare />, children: [{ path: '/display', element: <DisplayPage /> }] },
])
