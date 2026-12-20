import { View, Text } from '@tarojs/components'
import Taro, { useDidShow } from '@tarojs/taro'
import { useState } from 'react'
import { ProductCard, ProductItem } from '../../components/ProductCard'
import { Skeleton } from '../../components/Skeleton'
import { request } from '../../services/request'

export default function HomePage() {
  const [items, setItems] = useState<ProductItem[] | null>(null)

  useDidShow(() => {
    request<{ items: ProductItem[] }>('/api/products').then((data) => setItems(data.items)).catch(() => setItems([]))
  })

  return (
    <View className='page'>
      <View className='hero'>
        <Text className='hero-kicker'>INTERVIEW LAB</Text>
        <Text className='hero-title'>把一笔订单讲清楚</Text>
        <Text className='hero-sub'>秒杀预扣、价格快照、支付验签、超时关单，都走同一条链路。</Text>
      </View>
      <View className='entry-row'>
        <View className='entry' onClick={() => Taro.navigateTo({ url: '/packageMarketing/pages/seckill/index' })}>
          <Text className='entry-title'>秒杀</Text>
          <Text className='entry-desc'>Redis 预扣库存</Text>
        </View>
        <View className='entry' onClick={() => Taro.navigateTo({ url: '/packageMarketing/pages/group/index' })}>
          <Text className='entry-title'>拼团</Text>
          <Text className='entry-desc'>两人成团价</Text>
        </View>
      </View>
      {items === null ? <Skeleton /> : items.length === 0 ? <View className='empty'>暂时没有商品</View> : items.map((item) => <ProductCard key={item.id} item={item} />)}
    </View>
  )
}
