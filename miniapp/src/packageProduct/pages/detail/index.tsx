import { Button, Image, Text, View } from '@tarojs/components'
import Taro, { useRouter } from '@tarojs/taro'
import { useEffect, useState } from 'react'
import { Price } from '../../../components/Price'
import { Skeleton } from '../../../components/Skeleton'
import { SkuItem, SkuSelector } from '../../../components/SkuSelector'
import { ensureLogin, request } from '../../../services/request'

interface Detail {
  id: number
  title: string
  subtitle: string
  cover: string
  detail: string
  attributes: { name: string; values: string[] }[]
  skus: SkuItem[]
}

export default function DetailPage() {
  const router = useRouter()
  const [detail, setDetail] = useState<Detail | null>(null)
  const [selected, setSelected] = useState<Record<string, string>>({})
  const [sku, setSku] = useState<SkuItem | null>(null)

  useEffect(() => {
    const id = router.params.id
    if (!id) return
    request<Detail>(`/api/products/${id}`).then((data) => {
      const first = data.skus[0]
      const preset = first ? first.specs : {}
      setSelected(preset)
      setSku(first || null)
      setDetail(data)
    }).catch(() => setDetail(null))
  }, [router.params.id])

  async function addCart() {
    if (!ensureLogin() || !sku) return
    await request('/api/cart/items', { method: 'POST', data: { sku_id: sku.id, qty: 1 } })
    Taro.showToast({ title: '已加入购物车', icon: 'success' })
  }

  function buyNow() {
    if (!ensureLogin() || !sku) return
    Taro.setStorageSync('checkout_items', JSON.stringify([{ sku_id: sku.id, qty: 1 }]))
    Taro.navigateTo({ url: '/packageTrade/pages/checkout/index' })
  }

  if (!detail) return <View className='page'><Skeleton /></View>
  const price = sku?.sale_price || detail.skus[0]?.sale_price || 0
  const market = sku?.market_price || detail.skus[0]?.market_price

  return (
    <View className='page' style={{ paddingBottom: '140px' }}>
      <Image className='cover' style={{ width: '100%', height: '420px' }} src={detail.cover} mode='aspectFill' lazyLoad />
      <View className='card' style={{ marginTop: '16px' }}>
        <Price cents={price} market={market} large />
        <Text className='title' style={{ display: 'block', marginTop: '12px' }}>{detail.title}</Text>
        <Text className='muted' style={{ display: 'block', marginTop: '8px' }}>{detail.subtitle}</Text>
      </View>
      <View className='card'>
        <SkuSelector attributes={detail.attributes} skus={detail.skus} selected={selected} onChange={(next, matched) => { setSelected(next); setSku(matched) }} />
      </View>
      <View className='card'><Text>{detail.detail}</Text></View>
      <View className='bottom-bar'>
        <Button className='btn btn-ghost' onClick={addCart}>加入购物车</Button>
        <Button className='btn btn-danger' onClick={buyNow}>立即购买</Button>
      </View>
    </View>
  )
}
