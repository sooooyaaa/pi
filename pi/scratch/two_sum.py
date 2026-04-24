"""
两数之和

给定一个整数数组 nums 和一个目标值 target，请你在该数组中找出和为目标值的那两个整数，
并返回它们的数组下标。

你可以假设每种输入只会对应一个答案，并且你不能使用同一个元素两次。
"""

from typing import List

def two_sum(nums: List[int], target: int) -> List[int]:
    """
    两数之和解决方案

    Args:
        nums: 整数数组
        target: 目标值

    Returns:
        两个数的下标列表
    """
    # 使用字典存储数字及其索引
    # key: 数字, value: 索引
    num_to_index = {}

    for i, num in enumerate(nums):
        complement = target - num
        if complement in num_to_index:
            return [num_to_index[complement], i]
        num_to_index[num] = i

    # 题目保证有解，所以这里不会执行到
    return []


def main():
    """测试用例"""
    # 测试用例 1
    nums1 = [2, 7, 11, 15]
    target1 = 9
    print(f"测试用例 1:")
    print(f"  nums: {nums1}, target: {target1}")
    print(f"  结果: {two_sum(nums1, target1)}")  # 期望输出: [0, 1]

    print()

    # 测试用例 2
    nums2 = [3, 2, 4]
    target2 = 6
    print(f"测试用例 2:")
    print(f"  nums: {nums2}, target: {target2}")
    print(f"  结果: {two_sum(nums2, target2)}")  # 期望输出: [1, 2]

    print()

    # 测试用例 3
    nums3 = [3, 3]
    target3 = 6
    print(f"测试用例 3:")
    print(f"  nums: {nums3}, target: {target3}")
    print(f"  结果: {two_sum(nums3, target3)}")  # 期望输出: [0, 1]


if __name__ == "__main__":
    main()
