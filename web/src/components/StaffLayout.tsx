import { LogOut, MonitorSmartphone, Smartphone } from 'lucide-react'
import { Navigate, NavLink, Outlet, useLocation, useNavigate } from 'react-router'
import { toast } from 'sonner'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { useLogout, useLogoutOtherDevices, useMe } from '@/lib/auth'
import { cn } from '@/lib/utils'

/** Wraps every staff screen: checks the login, and draws the top bar unless `bare`. */
export function StaffLayout({ bare = false }: { bare?: boolean }) {
  const { data: me, isPending } = useMe()
  const location = useLocation()
  const navigate = useNavigate()
  const logout = useLogout()
  const logoutOthers = useLogoutOtherDevices()

  if (isPending) return null
  if (!me) return <Navigate to="/login" replace state={{ from: location.pathname }} />
  if (bare) return <Outlet />

  return (
    <div className="min-h-svh bg-muted/40">
      <header className="sticky top-0 z-10 border-b bg-background">
        <div className="mx-auto flex h-14 max-w-6xl items-center gap-4 px-4">
          <span className="font-semibold">OPDly</span>
          <span className="hidden text-sm text-muted-foreground sm:inline">{me.clinic?.name}</span>
          <nav className="ml-2 flex gap-1">
            <NavItem to="/queue">Queue</NavItem>
            <NavItem to="/medicines">Medicines</NavItem>
            <NavItem to="/sets">Sets</NavItem>
            <NavItem to="/settings">Settings</NavItem>
          </nav>
          <div className="ml-auto flex items-center gap-2">
            <Button
              variant="ghost"
              size="sm"
              onClick={() => window.open('/display', '_blank')}
              title="Open the screen for the waiting room"
            >
              <MonitorSmartphone /> <span className="hidden sm:inline">Clinic screen</span>
            </Button>
            <DropdownMenu>
              <DropdownMenuTrigger render={<Button variant="outline" size="sm" />}>
                {me.display_name}
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" className="w-56">
                <DropdownMenuGroup>
                  <DropdownMenuLabel>
                    {me.display_name} · <span className="capitalize">{me.role}</span>
                  </DropdownMenuLabel>
                </DropdownMenuGroup>
                <DropdownMenuSeparator />
                <DropdownMenuItem
                  onClick={() =>
                    logoutOthers.mutate(undefined, {
                      onSuccess: () => toast.success('Logged out on your other devices'),
                    })
                  }
                >
                  <Smartphone /> Log out other devices
                </DropdownMenuItem>
                <DropdownMenuItem
                  onClick={() =>
                    logout.mutate(undefined, { onSuccess: () => navigate('/login') })
                  }
                >
                  <LogOut /> Log out
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-4 py-6">
        <Outlet />
      </main>
    </div>
  )
}

function NavItem({ to, children }: { to: string; children: string }) {
  return (
    <NavLink
      to={to}
      className={({ isActive }) =>
        cn(
          'rounded-md px-3 py-1.5 text-sm',
          isActive ? 'bg-muted font-medium' : 'text-muted-foreground hover:text-foreground',
        )
      }
    >
      {children}
    </NavLink>
  )
}
