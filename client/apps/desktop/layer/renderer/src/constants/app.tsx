import { getStorageNS } from "@follow/utils/ns"

/// Feed
export const FEED_COLLECTION_LIST = "collections"
export const FEED_LATER = "later"
export const FEED_READ = "read"
export const FEED_FEATURED = "featured"
/// Local storage keys
export const QUERY_PERSIST_KEY = getStorageNS("REACT_QUERY_OFFLINE_CACHE")
export const I18N_LOCALE_KEY = getStorageNS("I18N_LOCALE")

/// Route Keys
export const ROUTE_VIEW_ALL = "all"
export const ROUTE_FEED_PENDING = "all"
export const isReaderTimeline = (feedId?: string) =>
  feedId === FEED_FEATURED || feedId === ROUTE_FEED_PENDING
export const topicId = (feedId?: string) => feedId?.match(/^topic-([1-9]\d*)$/)?.[1]
export const isReaderList = (feedId?: string) =>
  !!topicId(feedId) ||
  isReaderTimeline(feedId) ||
  feedId === FEED_LATER ||
  feedId === FEED_READ ||
  feedId === FEED_COLLECTION_LIST
export const ROUTE_ENTRY_PENDING = "pending"
export const ROUTE_FEED_IN_FOLDER = "folder-"
export const ROUTE_FEED_IN_LIST = "list-"
export const ROUTE_FEED_IN_INBOX = "inbox-"
export const ROUTE_TIMELINE_OF_VIEW = "view-"
