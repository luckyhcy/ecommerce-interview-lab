import { Image, Text, View } from '@tarojs/components'
import Taro from '@tarojs/taro'
import { Price } from './Price'

export interface ProductItem {
  id: number
  title: string
  subtitle?: string
  cover?: string
  min_price: number
  market_price?: number
}

export function ProductCard({ item }: { item: ProductItem }) {
  return (
    <View className='product-card' onClick={() => Taro.navigateTo({ url: `/packageProduct/pages/detail/index?id=${item.id}` })}>
      <Image className='cover' src={item.cover || ''} mode='aspectFill' lazyLoad />
      <View className='product-body'>
        <View>
          <Text className='title'>{item.title}</Text>
          {item.subtitle ? <Text className='muted' style={{ display: 'block', marginTop: '8px' }}>{item.subtitle}</Text> : null}
        </View>
        <Price cents={item.min_price} market={item.market_price} />
      </View>
    </View>
  )
}
