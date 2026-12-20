export default defineAppConfig({
  pages: [
    'pages/home/index',
    'pages/category/index',
    'pages/cart/index',
    'pages/profile/index'
  ],
  subPackages: [
    { root: 'packageProduct', pages: ['pages/detail/index'] },
    {
      root: 'packageTrade',
      pages: ['pages/checkout/index', 'pages/pay/index', 'pages/orders/index', 'pages/order-detail/index']
    },
    { root: 'packageUser', pages: ['pages/login/index', 'pages/address/index', 'pages/coupons/index'] },
    { root: 'packageMarketing', pages: ['pages/seckill/index', 'pages/group/index'] }
  ],
  preloadRule: {
    'pages/home/index': {
      network: 'all',
      packages: ['packageProduct']
    }
  },
  window: {
    backgroundTextStyle: 'light',
    navigationBarBackgroundColor: '#16181d',
    navigationBarTitleText: '实验商城',
    navigationBarTextStyle: 'white',
    backgroundColor: '#f4f5f7'
  },
  tabBar: {
    color: '#8b909a',
    selectedColor: '#16181d',
    backgroundColor: '#ffffff',
    borderStyle: 'white',
    list: [
      { pagePath: 'pages/home/index', text: '首页', iconPath: 'assets/home.png', selectedIconPath: 'assets/home-on.png' },
      { pagePath: 'pages/category/index', text: '分类', iconPath: 'assets/grid.png', selectedIconPath: 'assets/grid-on.png' },
      { pagePath: 'pages/cart/index', text: '购物车', iconPath: 'assets/cart.png', selectedIconPath: 'assets/cart-on.png' },
      { pagePath: 'pages/profile/index', text: '我的', iconPath: 'assets/user.png', selectedIconPath: 'assets/user-on.png' }
    ]
  }
})
