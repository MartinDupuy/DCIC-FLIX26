import { useQuery } from '@tanstack/react-query'

interface SystemStatus {
  phase: 'cleaning' | 'indexing' | 'ready'
  progress: number
  recommender_ready: boolean
  services: {
    catalog: 'healthy' | 'unhealthy' | 'unreachable'
    recommender: 'healthy' | 'unhealthy' | 'unreachable'
    user: 'healthy' | 'unhealthy' | 'unreachable'
    llm: 'healthy' | 'unhealthy' | 'unreachable'
  }
  gateway: string
  timestamp: string
}

async function fetchSystemStatus(): Promise<SystemStatus> {
  const res = await fetch('/api/status')
  if (!res.ok) {
    throw new Error(`Gateway no disponible (HTTP ${res.status})`)
  }
  return res.json()
}

export default function Dashboard() {
  const { data, error, isLoading, isError } = useQuery<SystemStatus>({
    queryKey: ['system-status'],
    queryFn: fetchSystemStatus,
    refetchInterval: 2000,
  })

  return (
    <div className="max-w-4xl mx-auto px-4 py-8">
      <h1 className="text-2xl font-bold mb-6 text-slate-100 flex items-center gap-2">
        <span>Estado del Sistema</span>
      </h1>

      {isLoading && (
        <div className="p-6 bg-slate-800 rounded-lg border border-slate-700 text-slate-400 animate-pulse">
          Consultando estado de los servicios...
        </div>
      )}

      {isError && (
        <div className="p-6 bg-red-950/80 border border-red-700/80 rounded-lg text-red-200 mb-6">
          <div className="font-semibold text-lg mb-1 flex items-center gap-2">
            <span>⚠️ Gateway no disponible</span>
          </div>
          <p className="text-sm text-red-300">
            {error instanceof Error ? error.message : 'Error al comunicarse con el backend vía /api/status.'}
          </p>
        </div>
      )}

      {data && (
        <div className="space-y-6">
          {/* Tarjeta de Fase y Progreso */}
          <div className="p-6 bg-slate-800/80 rounded-lg border border-slate-700 space-y-4">
            <div className="flex flex-wrap justify-between items-center gap-4">
              <div>
                <span className="text-xs uppercase tracking-wider text-slate-400 font-semibold">Fase actual</span>
                <div className="text-2xl font-extrabold text-indigo-400 capitalize">{data.phase}</div>
              </div>
              <div>
                <span className="text-xs uppercase tracking-wider text-slate-400 font-semibold">Recomendador</span>
                <div>
                  <span
                    className={`inline-block px-3 py-1 text-xs font-semibold rounded-full mt-1 ${
                      data.recommender_ready
                        ? 'bg-emerald-900/70 text-emerald-300 border border-emerald-600/60'
                        : 'bg-amber-900/70 text-amber-300 border border-amber-600/60'
                    }`}
                  >
                    {data.recommender_ready ? 'Listo' : 'En preparación'}
                  </span>
                </div>
              </div>
            </div>

            <div>
              <div className="flex justify-between text-xs text-slate-400 mb-1">
                <span>Progreso</span>
                <span>{data.progress}%</span>
              </div>
              <div className="w-full bg-slate-700 rounded-full h-3 overflow-hidden">
                <div
                  className="bg-indigo-500 h-3 rounded-full transition-all duration-500"
                  style={{ width: `${data.progress}%` }}
                />
              </div>
            </div>
          </div>

          {/* Estado de Microservicios de Dominio */}
          <div className="p-6 bg-slate-800/80 rounded-lg border border-slate-700">
            <h2 className="text-base font-semibold text-slate-200 mb-4">Servicios de Dominio</h2>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              {Object.entries(data.services).map(([name, svcStatus]) => {
                const isHealthy = svcStatus === 'healthy'
                const isUnreachable = svcStatus === 'unreachable'
                return (
                  <div
                    key={name}
                    className="flex justify-between items-center p-3.5 bg-slate-900/60 rounded border border-slate-700/60"
                  >
                    <span className="font-medium text-slate-300 capitalize">{name}-service</span>
                    <span
                      className={`text-xs px-2.5 py-0.5 rounded-full font-medium ${
                        isHealthy
                          ? 'bg-emerald-950 text-emerald-400 border border-emerald-800'
                          : isUnreachable
                          ? 'bg-rose-950 text-rose-400 border border-rose-800'
                          : 'bg-amber-950 text-amber-400 border border-amber-800'
                      }`}
                    >
                      {svcStatus}
                    </span>
                  </div>
                )
              })}
            </div>
            <div className="mt-4 pt-3 border-t border-slate-700/50 flex justify-between text-xs text-slate-400">
              <span>API Gateway: {data.gateway}</span>
              <span>Última actualización: {new Date(data.timestamp).toLocaleTimeString()}</span>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
