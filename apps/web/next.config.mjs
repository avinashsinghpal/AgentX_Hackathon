
const deployEnv = (
  process.env.ENV ||
  process.env.DEPLOY_ENV ||
  process.env.SELLER_RESOLVE_ENV ||
  ''
)
  .trim()
  .toLowerCase()

const isProdLikeEnv = ['production', 'prod', 'staging'].includes(deployEnv)

if (isProdLikeEnv && process.env.NEXT_PUBLIC_DEMO_MODE === 'true') {
  throw new Error(
    'NEXT_PUBLIC_DEMO_MODE=true is forbidden when building for production or staging.'
  )
}

/** @type {import('next').NextConfig} */
const nextConfig = {
  output: 'standalone',

  typescript: {
    ignoreBuildErrors: false,
  },

  images: {
    unoptimized: true,
  },

  async rewrites() {
    return [
      {
        source: '/api/:path*',
        destination:
          process.env.API_PROXY_URL || 'http://127.0.0.1:8000/api/:path*',
      },
    ]
  },
}

export default nextConfig
