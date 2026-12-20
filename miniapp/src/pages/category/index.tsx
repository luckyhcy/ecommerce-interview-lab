import { Text, View } from '@tarojs/components'
import { useDidShow } from '@tarojs/taro'
import { useState } from 'react'
import { ProductCard, ProductItem } from '../../components/ProductCard'
import { Skeleton } from '../../components/Skeleton'
import { request } from '../../services/request'

interface Category {
  id: number
  name: string
}

export default function CategoryPage() {
  const [categories, setCategories] = useState<Category[]>([])
  const [current, setCurrent] = useState<number | null>(null)
  const [items, setItems] = useState<ProductItem[] | null>(null)

  async function load(categoryId: number | null) {
    setItems(null)
    const query = categoryId ? `?category_id=${categoryId}` : ''
    const data = await request<{ items: ProductItem[] }>(`/api/products${query}`)
    setItems(data.items)
  }

  useDidShow(() => {
    request<Category[]>('/api/categories').then((rows) => {
      setCategories(rows)
      load(null)
    }).catch(() => setItems([]))
  })

  return (
    <View className='page'>
      <View className='chip-row'>
        <Text className={current === null ? 'chip on' : 'chip'} onClick={() => { setCurrent(null); load(null) }}>全部</Text>
        {categories.map((item) => (
          <Text key={item.id} className={current === item.id ? 'chip on' : 'chip'} onClick={() => { setCurrent(item.id); load(item.id) }}>
            {item.name}
          </Text>
        ))}
      </View>
      {items === null ? <Skeleton lines={2} /> : items.map((item) => <ProductCard key={item.id} item={item} />)}
    </View>
  )
}
